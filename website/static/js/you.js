/* "You on that planet": redoes the weight and age sums as the visitor types.

   The page already shows an example visitor (70 kg, 30 years old), worked
   out on the server, so it reads fine without JavaScript. This script
   un-hides the "I weigh ... and I'm ... years old" line and recalculates
   in the browser. Nothing is sent anywhere: no requests, no cookies, no
   local storage. The planet's numbers come from the section's data-*
   attributes (see website/you.py and templates/_you.html). */

(function () {
  "use strict";

  var box = document.getElementById("you");
  if (!box) return;
  var form = box.querySelector(".you-form");
  form.hidden = false;

  var gravity = parseFloat(box.getAttribute("data-gravity"));
  var period = parseFloat(box.getAttribute("data-period-days"));
  var minimum = box.getAttribute("data-minimum") === "true";
  var weightField = document.getElementById("you-weight");
  var ageField = document.getElementById("you-age");
  var unitField = document.getElementById("you-unit");

  function out(name) { return box.querySelector('[data-you="' + name + '"]'); }

  // Numbers rounded for people, the same way the server does
  // (facts.nice_number): 3 significant digits, commas from 100 up.
  function nice(x) {
    if (Math.abs(x) >= 100) return Math.round(x).toLocaleString("en-US");
    return String(Number(x.toPrecision(3)));
  }

  // Visitors in the US see pounds first. Only the browser's language
  // setting is read for this; nothing is remembered.
  if ((navigator.language || "") === "en-US") {
    unitField.value = "lb";
    weightField.value = "154";
  }

  function number(field) {
    var x = parseFloat(field.value);
    return isFinite(x) && x >= 0 ? x : null;
  }

  function update() {
    var unit = unitField.value;
    var weight = number(weightField);
    var age = number(ageField);

    if (!isNaN(gravity) && out("weight")) {
      if (weight !== null && weight > 0) {
        out("weight-intro").textContent = "You'd weigh";
        out("weight").textContent = (minimum ? "at least " : "") + nice(weight * gravity);
      } else {
        out("weight-intro").textContent = "Type your weight above to see it";
        out("weight").textContent = "…";
      }
      out("unit").textContent = unit;
    }

    if (!isNaN(period) && out("age")) {
      if (age !== null) {
        out("age-intro").textContent = "You'd be";
        out("age").textContent = nice(age * 365.25 / period);
      } else {
        out("age-intro").textContent = "Type your age above to see it";
        out("age").textContent = "…";
      }
    }
  }

  [weightField, ageField, unitField].forEach(function (field) {
    field.addEventListener("input", update);
  });
  update();
})();
