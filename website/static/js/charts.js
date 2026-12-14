/* Draws the two charts on /charts with Chart.js.

   How the data gets here:
   1. Flask (views.py -> charts.py) counts the planets with SQL.
   2. The template writes those counts into the page as JSON, inside
      <script type="application/json" id="chart-data">.
   3. This file reads that JSON and hands it to Chart.js, which draws on
      the <canvas> elements.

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
})();
