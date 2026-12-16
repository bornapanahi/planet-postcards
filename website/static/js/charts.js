/* Draws the six charts on /charts with Chart.js.

   How the data gets here:
   1. Flask (views.py -> charts.py) counts the planets with SQL.
   2. The template writes those counts into the page as JSON, inside
      <script type="application/json" id="chart-data">.
   3. This file reads that JSON and hands it to Chart.js, which draws on
      the <canvas> elements.

   The two scatter charts (Questions 4 and 5) have thousands of dots, so
   their dots are not in the page: they are fetched from /charts/points.json
   only when you scroll near them (see "Scatter charts" below).

   Nothing here calculates a number: every count comes from the server, so
   the chart, the table under it and the sentences above it always agree. */

(function () {
  "use strict";

  if (typeof Chart === "undefined") return;   // Chart.js didn't load: the tables still work

  var data = JSON.parse(document.getElementById("chart-data").textContent);

  // ---- Colors and fonts (cream paper, ink text) ----
  // One fixed color per method, so a method always keeps its color (the
  // same ones as the swatches in charts.css). Checked for color-blind
  // separation against the cream paper.
  var METHOD_COLORS = {
    "Transit": "#d4472c",
    "Radial Velocity": "#4566b5",
    "Microlensing": "#24927a",
    "Imaging": "#b98a1f",
    "Other methods": "#8a8496",
  };
  var PAPER = "#f3ead8";
  var INK = "#1c1b29";
  var INK_MUTED = "#5d586c";
  var GRID = "rgba(28, 27, 41, 0.12)";
  var RED = "#d4472c";       // sizes between Earth and Neptune
  var GRAY = "#9a94a6";      // every other size

  Chart.defaults.font.family = "Inter, system-ui, sans-serif";
  Chart.defaults.font.size = 13;
  Chart.defaults.color = INK_MUTED;

  // People who ask their system for less motion get no animation at all.
  var narrow = window.matchMedia("(max-width: 640px)").matches;   // phones

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduceMotion) {
    Chart.defaults.animation = false;
  } else {
    Chart.defaults.animation.duration = 500;   // short and quiet: bars grow once
  }

  function number(n) { return n.toLocaleString("en-US"); }
  function percent(share) { return (share * 100).toFixed(1) + "%"; }

  var tooltipStyle = {
    backgroundColor: INK,
    titleColor: "#fff",
    bodyColor: "#eceaf2",
    footerColor: "#eceaf2",
    padding: 10,
    cornerRadius: 3,
    titleFont: { family: "'Space Grotesk', system-ui, sans-serif", weight: "700", size: 14 },
  };

  // ---- Chart 1: planets found each year, stacked by method ----
  var d = data.discoveries;
  var discoveryCanvas = document.getElementById("chart-discoveries");
  if (discoveryCanvas && d.years.length) {
    new Chart(discoveryCanvas, {
      type: "bar",
      data: {
        labels: d.years,
        datasets: d.series.map(function (series) {
          return {
            label: series.label,
            data: series.counts,
            backgroundColor: METHOD_COLORS[series.label],
            // A thin paper-colored line between stacked pieces keeps them apart.
            borderColor: PAPER,
            borderWidth: { top: 1 },
            borderSkipped: "bottom",
          };
        }),
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,          // the box in charts.css sets the height
        interaction: { mode: "index", intersect: false },   // hover anywhere above a year
        scales: {
          x: {
            stacked: true,
            grid: { display: false },
            ticks: { maxRotation: 0, autoSkipPadding: 14 },
          },
          y: {
            stacked: true,
            beginAtZero: true,
            grid: { color: GRID },
            border: { display: false },
            title: { display: true, text: "Planets found that year", color: INK_MUTED },
            ticks: { callback: function (v) { return number(v); } },
          },
        },
        plugins: {
          legend: {
            position: "top",
            align: "start",
            // Smaller on phones, so the legend doesn't squeeze the bars.
            labels: narrow
              ? { color: INK, boxWidth: 9, boxHeight: 9, padding: 7, font: { size: 11 } }
              : { color: INK, boxWidth: 12, boxHeight: 12, padding: 14 },
          },
          tooltip: Object.assign({}, tooltipStyle, {
            // Leave out methods that found nothing that year.
            filter: function (item) { return item.raw > 0; },
            callbacks: {
              label: function (item) { return " " + item.dataset.label + ": " + number(item.raw); },
              footer: function (items) {
                return "Total: " + number(d.totals[items[0].dataIndex]) + " planets";
              },
            },
          }),
        },
      },
    });
  }

  // ---- Chart 2: how many planets have each size ----
  var s = data.sizes;

  // A small Chart.js plugin that draws a dashed line, with a name, where
  // Earth, Neptune and Jupiter would sit. The server says which bar each
  // falls in and how far across it (0 = left edge, 1 = right edge).
  var referenceLines = {
    id: "referenceLines",
    afterDatasetsDraw: function (chart) {
      var ctx = chart.ctx;
      var area = chart.chartArea;
      var bars = chart.getDatasetMeta(0).data;
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = INK;
      ctx.fillStyle = INK;
      ctx.font = "600 12px Inter, system-ui, sans-serif";
      ctx.textAlign = "center";
      s.markers.forEach(function (m) {
        var bar = bars[m.bin];
        if (!bar) return;
        // A bar's full slot is the gap between neighboring bar centers.
        var slot = bars.length > 1 ? Math.abs(bars[1].x - bars[0].x) : bar.width;
        var x = bar.x - slot / 2 + m.fraction * slot;
        ctx.beginPath();
        ctx.moveTo(x, area.top + 16);
        ctx.lineTo(x, area.bottom);
        ctx.stroke();
        ctx.fillText(m.name, x, area.top + 10);
      });
      ctx.restore();
    },
  };

  var sizeCanvas = document.getElementById("chart-sizes");
  if (sizeCanvas && s.total) {
    new Chart(sizeCanvas, {
      type: "bar",
      data: {
        labels: s.bins.map(function (b) { return b.label; }),
        datasets: [{
          label: "Planets",
          data: s.bins.map(function (b) { return b.count; }),
          backgroundColor: s.bins.map(function (b) { return b.between ? RED : GRAY; }),
          borderRadius: { topLeft: 3, topRight: 3 },
          categoryPercentage: 0.92,
          barPercentage: 0.92,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        layout: { padding: { top: 6 } },
        interaction: { mode: "index", intersect: false },   // easy to tap on a phone
        scales: {
          x: {
            grid: { display: false },
            title: { display: true, text: "Size, in Earth radii", color: INK_MUTED },
            ticks: {
              maxRotation: 0,
              autoSkipPadding: 10,
              // Under each bar, just its lower edge (e.g. "2.00").
              callback: function (value, index) { return s.bins[index].low.toFixed(2); },
            },
          },
          y: {
            beginAtZero: true,
            grace: "8%",                  // room at the top for the planet names
            grid: { color: GRID },
            border: { display: false },
            title: { display: true, text: "Planets", color: INK_MUTED },
            ticks: { callback: function (v) { return number(v); } },
          },
        },
        plugins: {
          legend: { display: false },     // one color meaning is explained in the caption
          tooltip: Object.assign({}, tooltipStyle, {
            callbacks: {
              title: function (items) { return s.bins[items[0].dataIndex].label + " Earth radii"; },
              label: function (item) {
                var bin = s.bins[item.dataIndex];
                return " " + number(bin.count) + " planets (" + percent(bin.share) + ")";
              },
            },
          }),
        },
      },
      plugins: [referenceLines],
    });
  }

  // ---- Chart 3: how far away, stacked by method (like chart 1) ----
  var ds = data.distances;
  var distanceCanvas = document.getElementById("chart-distances");
  if (distanceCanvas && ds.total) {
    new Chart(distanceCanvas, {
      type: "bar",
      data: {
        labels: ds.labels,
        datasets: ds.series.map(function (series) {
          return {
            label: series.label,
            data: series.counts,
            backgroundColor: METHOD_COLORS[series.label],
            borderColor: PAPER,
            borderWidth: { top: 1 },
            borderSkipped: "bottom",
          };
        }),
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          x: {
            stacked: true,
            grid: { display: false },
            title: { display: true, text: "Distance from us, in light-years", color: INK_MUTED },
            ticks: {
              maxRotation: 0,
              autoSkipPadding: 10,
              // Under each bar, just its nearer edge (e.g. "64").
              callback: function (value, index) { return number(4 * Math.pow(2, index)); },
            },
          },
          y: {
            stacked: true,
            beginAtZero: true,
            grid: { color: GRID },
            border: { display: false },
            title: { display: true, text: "Planets", color: INK_MUTED },
            ticks: { callback: function (v) { return number(v); } },
          },
        },
        plugins: {
          legend: {
            position: "top",
            align: "start",
            labels: narrow
              ? { color: INK, boxWidth: 9, boxHeight: 9, padding: 7, font: { size: 11 } }
              : { color: INK, boxWidth: 12, boxHeight: 12, padding: 14 },
          },
          tooltip: Object.assign({}, tooltipStyle, {
            filter: function (item) { return item.raw > 0; },
            callbacks: {
              title: function (items) { return ds.labels[items[0].dataIndex] + " light-years"; },
              label: function (item) { return " " + item.dataset.label + ": " + number(item.raw); },
              footer: function (items) {
                return "Total: " + number(ds.totals[items[0].dataIndex]) + " planets";
              },
            },
          }),
        },
      },
    });
  }

  // ---- Chart 6: how many planets share a star ----
  var f = data.families;

  // Writes the exact count on top of each bar, so even a bar too short to
  // see (one star with 8 planets) still shows its number.
  var barNumbers = {
    id: "barNumbers",
    afterDatasetsDraw: function (chart) {
      var ctx = chart.ctx;
      ctx.save();
      ctx.fillStyle = INK;
      ctx.font = "600 12px Inter, system-ui, sans-serif";
      ctx.textAlign = "center";
      chart.getDatasetMeta(0).data.forEach(function (bar, i) {
        ctx.fillText(number(chart.data.datasets[0].data[i]), bar.x, bar.y - 6);
      });
      ctx.restore();
    },
  };

  var familyCanvas = document.getElementById("chart-families");
  if (familyCanvas && f.total_stars) {
    new Chart(familyCanvas, {
      type: "bar",
      data: {
        labels: f.sizes,
        datasets: [{
          label: "Stars",
          data: f.stars,
          // Red for stars with company (two or more planets).
          backgroundColor: f.sizes.map(function (n) { return n > 1 ? RED : GRAY; }),
          borderRadius: { topLeft: 3, topRight: 3 },
          categoryPercentage: 0.8,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        layout: { padding: { top: 18 } },
        interaction: { mode: "index", intersect: false },
        scales: {
          x: {
            grid: { display: false },
            title: { display: true, text: "Known planets around the star", color: INK_MUTED },
          },
          y: {
            beginAtZero: true,
            grid: { color: GRID },
            border: { display: false },
            title: { display: true, text: "Stars", color: INK_MUTED },
            ticks: { callback: function (v) { return number(v); } },
          },
        },
        plugins: {
          legend: { display: false },
          tooltip: Object.assign({}, tooltipStyle, {
            callbacks: {
              title: function (items) {
                var n = f.sizes[items[0].dataIndex];
                return n + " known planet" + (n > 1 ? "s" : "");
              },
              label: function (item) {
                var i = item.dataIndex;
                return " " + number(f.stars[i]) + " star" + (f.stars[i] !== 1 ? "s" : "") +
                       ", " + number(f.planets[i]) + " planets in all";
              },
            },
          }),
        },
      },
      plugins: [barNumbers],
    });
  }

  // ---- Scatter charts (Questions 4 and 5) ----
  // Their dots come from /charts/points.json, fetched once, the first time
  // either chart is about to scroll into view. Each dot is a short list:
  //   orbits: [days, Earth masses, name number, method number, 1 if minimum mass]
  //   light:  [sunlight vs Earth, Earth radii, name number]
  // and "names" holds each planet's name once.

  var points = null;          // the downloaded dots, once they arrive
  var waiting = [];           // charts to draw when they do

  function loadPoints(draw) {
    if (points) { draw(points); return; }
    waiting.push(draw);
    if (waiting.length > 1) return;   // already on its way
    fetch(data.points_url)
      .then(function (r) { return r.json(); })
      .then(function (json) {
        points = json;
        waiting.forEach(function (fn) { fn(points); });
      })
      .catch(function () {
        document.querySelectorAll(".chart-loading").forEach(function (p) {
          p.textContent = "The dots didn't load. The table below has the same numbers.";
        });
      });
  }

  // The same rule the site uses for addresses: "Kepler-22 b" -> "kepler-22-b".
  function slug(name) {
    return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  }

  function plain(n) {
    // Short numbers for tooltips: 3 significant figures, with commas.
    if (n >= 1000) return number(Math.round(n));
    return Number(n.toPrecision(3)).toString();
  }

  // On a log scale, only label the powers of ten (0.1, 1, 10, 100 ...).
  function isTen(value) {
    var power = Math.log10(value);
    return Math.abs(power - Math.round(power)) < 1e-9;
  }

  // Short labels on phones, where "100,000,000" doesn't fit: 10k, 1M ...
  function short(value) {
    if (value >= 1e6) return value / 1e6 + "M";
    if (value >= 1e4) return value / 1e3 + "k";
    return value < 1 ? String(value) : number(value);
  }

  function tensOnly(value) {
    if (!isTen(value)) return "";
    if (!narrow) return value < 1 ? String(value) : number(value);
    // On a phone, every other power of ten if the axis is long, so the
    // labels don't run into each other.
    var decades = Math.log10(this.max / this.min);
    return decades <= 6 || Math.round(Math.log10(value)) % 2 === 0 ? short(value) : "";
  }

  function logAxis(title) {
    return {
      type: "logarithmic",
      // Grid lines only at the powers of ten, so the chart stays calm.
      grid: { color: function (c) { return c.tick && isTen(c.tick.value) ? GRID : "transparent"; } },
      border: { display: false },
      title: { display: true, text: title, color: INK_MUTED },
      ticks: { callback: tensOnly, autoSkip: false, maxRotation: 0 },
    };
  }

  // Click (or tap twice) a dot to open its planet's page. On a phone the
  // first tap shows the name; only a second tap on the same dot opens it.
  // A mouse hovers before it clicks, so on a computer one click is enough.
  function clickToOpen(names) {
    var shown = null, shownAt = 0;
    return {
      onHover: function (event, active) {
        var key = active.length ? active[0].datasetIndex + ":" + active[0].index : null;
        if (key !== shown) { shown = key; shownAt = Date.now(); }
        event.native.target.style.cursor = active.length ? "pointer" : "default";
      },
      onClick: function (event, active, chart) {
        if (!active.length) return;
        var hit = active[0];
        var key = hit.datasetIndex + ":" + hit.index;
        if (key !== shown || Date.now() - shownAt < 350) return;   // first tap
        var raw = chart.data.datasets[hit.datasetIndex].data[hit.index];
        if (raw.name === undefined) return;                     // Earth, Jupiter ...
        window.location.href = "/planet/" + slug(names[raw.name]);
      },
    };
  }

  // Earth, Neptune and Jupiter as ink diamonds, each with its name beside it.
  var referenceLabels = {
    id: "referenceLabels",
    afterDatasetsDraw: function (chart) {
      var ctx = chart.ctx;
      ctx.save();
      ctx.fillStyle = INK;
      ctx.font = "700 12px Inter, system-ui, sans-serif";
      ctx.textBaseline = "middle";
      chart.data.datasets.forEach(function (set, d) {
        if (!set.isReference) return;
        chart.getDatasetMeta(d).data.forEach(function (pt, i) {
          // A paper-colored outline first, so the name stays readable over dots.
          ctx.strokeStyle = PAPER;
          ctx.lineWidth = 3;
          ctx.lineJoin = "round";
          ctx.strokeText(set.data[i].label, pt.x + 9, pt.y);
          ctx.fillText(set.data[i].label, pt.x + 9, pt.y);
        });
      });
      ctx.restore();
    },
  };

  function referenceSet(refs, x, y) {
    return {
      label: "Our solar system",
      isReference: true,
      data: refs.map(function (r) { return { x: r[x], y: r[y], label: r.name }; }),
      pointStyle: "rectRot",
      pointRadius: 6,
      pointHoverRadius: 7,
      backgroundColor: INK,
      borderColor: PAPER,
      borderWidth: 1.5,
      order: -1,                  // drawn on top of the planets (last in the legend, see below)
    };
  }

  var dotSize = narrow ? 2 : 2.6;

  function scatterOptions(names, xTitle, yTitle) {
    var click = clickToOpen(names);
    return {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,           // thousands of dots: draw them at once
      interaction: { mode: "nearest", intersect: false },
      onHover: click.onHover,
      onClick: click.onClick,
      scales: { x: logAxis(xTitle), y: logAxis(yTitle) },
      plugins: {
        legend: {
          position: "top",
          align: "start",
          // Legend in dataset order (Chart.js would put "Our solar system"
          // first, because it is drawn on top).
          labels: Object.assign(
            { color: INK, usePointStyle: true, boxWidth: 8, boxHeight: 8,
              sort: function (a, b) { return a.datasetIndex - b.datasetIndex; } },
            narrow ? { padding: 7, font: { size: 11 } } : { padding: 14 }),
        },
      },
    };
  }

  function whenNear(box, draw) {
    if (!box) return;
    if (!("IntersectionObserver" in window)) { loadPoints(draw); return; }
    var watcher = new IntersectionObserver(function (entries) {
      if (!entries[0].isIntersecting) return;
      watcher.disconnect();
      loadPoints(draw);
    }, { rootMargin: "600px 0px" });
    watcher.observe(box);
  }

  function done(box) {
    var note = box.querySelector(".chart-loading");
    if (note) note.remove();
  }

  // ---- Chart 4: orbit length against mass ----
  var orbitBox = document.querySelector('[data-points="orbits"]');
  var od = data.orbits;

  // The hot Jupiter corner: orbits under 10 days, a quarter of Jupiter's
  // mass and up. Shaded first, so the dots are drawn over it.
  var hotCorner = {
    id: "hotCorner",
    beforeDatasetsDraw: function (chart) {
      var x = chart.scales.x, y = chart.scales.y, area = chart.chartArea;
      var right = x.getPixelForValue(10), bottom = y.getPixelForValue(od.hot_jupiter_mass);
      var ctx = chart.ctx;
      ctx.save();
      ctx.fillStyle = "rgba(212, 71, 44, 0.09)";
      ctx.fillRect(area.left, area.top, right - area.left, bottom - area.top);
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = RED;
      ctx.lineWidth = 1.5;
      ctx.strokeRect(area.left, area.top, right - area.left, bottom - area.top);
      ctx.restore();
    },
    // The name goes on last, on a paper-colored label, so dots can't hide it.
    afterDatasetsDraw: function (chart) {
      var right = chart.scales.x.getPixelForValue(10), top = chart.chartArea.top;
      var ctx = chart.ctx, text = "Hot Jupiters";
      ctx.save();
      ctx.font = "700 12px 'Space Grotesk', system-ui, sans-serif";
      var width = ctx.measureText(text).width;
      ctx.fillStyle = PAPER;
      ctx.fillRect(right - width - 10, top + 4, width + 8, 17);
      ctx.fillStyle = "#b3301a";
      ctx.textAlign = "right";
      ctx.fillText(text, right - 6, top + 16);
      ctx.restore();
    },
  };

  whenNear(orbitBox, function (pts) {
    var groups = pts.groups;
    var sets = groups.map(function (group, g) {
      var color = METHOD_COLORS[group];
      return {
        label: group,
        data: [],
        backgroundColor: function (c) { return c.raw && c.raw.minimum ? "transparent" : color; },
        borderColor: color,
        borderWidth: 1,
        pointRadius: dotSize,
        pointHoverRadius: dotSize + 3,
      };
    });
    pts.orbits.forEach(function (p) {
      sets[p[3]].data.push({ x: p[0], y: p[1], name: p[2], minimum: p[4] === 1 });
    });
    sets = sets.filter(function (s) { return s.data.length; });
    // In the legend, show every method as a filled dot.
    sets.forEach(function (s) { s.pointStyle = "circle"; });
    sets.push(referenceSet(od.references, "days", "mass"));

    var options = scatterOptions(pts.names, "Length of its year, in days", "Mass, in Earth masses");
    options.plugins.legend.labels.generateLabels = function (chart) {
      return Chart.defaults.plugins.legend.labels.generateLabels(chart).map(function (item) {
        var set = chart.data.datasets[item.datasetIndex];
        if (!set.isReference) item.fillStyle = set.borderColor;
        return item;
      });
    };
    options.plugins.tooltip = Object.assign({}, tooltipStyle, {
      callbacks: {
        title: function (items) {
          var raw = items[0].raw;
          return raw.label || pts.names[raw.name];
        },
        label: function (item) {
          var raw = item.raw;
          return [" Year: " + plain(raw.x) + " days",
                  " Mass: " + (raw.minimum ? "at least " : "") + plain(raw.y) + " Earth masses"];
        },
        footer: function (items) {
          return items[0].raw.label ? "" : "Click (or tap again) to open its page";
        },
      },
    });
    new Chart(document.getElementById("chart-orbits"), {
      type: "scatter",
      data: { datasets: sets },
      options: options,
      plugins: [hotCorner, referenceLabels],
    });
    done(orbitBox);
  });

  // ---- Chart 5: starlight against size ----
  var lightBox = document.querySelector('[data-points="light"]');
  var ld = data.light;

  // A dashed line at 100 times Earth's sunlight, with its name.
  var scorchedLine = {
    id: "scorchedLine",
    beforeDatasetsDraw: function (chart) {
      var x = chart.scales.x.getPixelForValue(ld.scorched), area = chart.chartArea;
      var ctx = chart.ctx;
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = INK;
      ctx.beginPath();
      ctx.moveTo(x, area.top);
      ctx.lineTo(x, area.bottom);
      ctx.stroke();
      ctx.restore();
    },
    // The name goes on last, on a paper-colored label, so dots can't hide it.
    afterDatasetsDraw: function (chart) {
      var x = chart.scales.x.getPixelForValue(ld.scorched), top = chart.chartArea.top;
      var ctx = chart.ctx, text = ld.scorched + "× Earth's sunlight →";
      ctx.save();
      ctx.font = "600 12px Inter, system-ui, sans-serif";
      var width = ctx.measureText(text).width;
      // No room on the right (on a phone)? Put it on the left of the line.
      var left = x + 6 + width > chart.chartArea.right;
      if (left) { text = ld.scorched + "× Earth's sunlight"; width = ctx.measureText(text).width; }
      var start = left ? x - 6 - width : x + 6;
      ctx.fillStyle = PAPER;
      ctx.fillRect(start - 3, top + 4, width + 6, 17);
      ctx.fillStyle = INK;
      ctx.textAlign = "left";
      ctx.fillText(text, start, top + 16);
      ctx.restore();
    },
  };

  whenNear(lightBox, function (pts) {
    var neptunes = [], others = [];
    pts.light.forEach(function (p) {
      var dot = { x: p[0], y: p[1], name: p[2] };
      (p[1] >= 2 && p[1] < 6 ? neptunes : others).push(dot);
    });
    function dots(label, list, color) {
      return { label: label, data: list, backgroundColor: color, borderColor: color,
               pointRadius: dotSize, pointHoverRadius: dotSize + 3 };
    }
    var sets = [
      dots("Neptune-sized (2–6 Earth radii)", neptunes, RED),
      dots("Other sizes", others, GRAY),
      referenceSet(ld.references, "light", "radius"),
    ];
    var options = scatterOptions(pts.names, "Sunlight it gets, compared with Earth (1)", "Size, in Earth radii");
    options.plugins.tooltip = Object.assign({}, tooltipStyle, {
      callbacks: {
        title: function (items) { return items[0].raw.label || pts.names[items[0].raw.name]; },
        label: function (item) {
          return [" Sunlight: " + plain(item.raw.x) + "× Earth's (estimated)",
                  " Size: " + plain(item.raw.y) + " Earth radii"];
        },
        footer: function (items) {
          return items[0].raw.label ? "" : "Click (or tap again) to open its page";
        },
      },
    });
    new Chart(document.getElementById("chart-light"), {
      type: "scatter",
      data: { datasets: sets },
      options: options,
      plugins: [scorchedLine, referenceLabels],
    });
    done(lightBox);
  });
})();
