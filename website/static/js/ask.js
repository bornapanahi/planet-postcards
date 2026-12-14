/* "Ask about this planet": sends the question to the server and shows the answer.

   The box is in the page's HTML but starts hidden, so visitors without
   JavaScript never see a box that can't work. This script un-hides it.
   The question goes to POST /planet/<slug>/ask as JSON (see website/ask.py).
   Nothing is stored in the browser: no cookies, no local storage. */

(function () {
  "use strict";

  var box = document.querySelector(".ask");
  if (!box || !window.fetch) return;
  box.hidden = false;

  var form = box.querySelector(".ask-form");
  var field = box.querySelector("#ask-question");
  var send = box.querySelector(".ask-send");
  var count = box.querySelector("[data-ask-count]");
  var answerBox = box.querySelector(".ask-answer");
  var asked = box.querySelector(".ask-asked");
  var text = box.querySelector(".ask-text");
  var errorBox = box.querySelector(".ask-error");
  var url = box.getAttribute("data-ask-url");

  function updateCount() { count.textContent = field.value.length; }
  field.addEventListener("input", updateCount);

  // The example questions fill the box, ready to send or edit.
  box.querySelectorAll(".ask-chip").forEach(function (chip) {
    chip.addEventListener("click", function () {
      field.value = chip.textContent;
      updateCount();
      field.focus();
    });
  });

  // Enter sends, Shift+Enter makes a new line (like a chat box).
  field.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event("submit"));
    }
  });

  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var question = field.value.trim();
    if (!question) { showError("Type a question first."); return; }

    errorBox.hidden = true;
    send.disabled = true;
    box.classList.add("ask-busy");
    send.querySelector("span").textContent = "Asking…";

    fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: question })
    })
      .then(function (response) {
        return response.json().then(function (data) { return { ok: response.ok, data: data }; },
                                     function () { return { ok: false, data: {} }; });
      })
      .then(function (result) {
        if (!result.ok || !result.data.answer) {
          showError(result.data.error || "Something went wrong. Try again in a minute.");
          return;
        }
        // textContent (not innerHTML) so the answer is always shown as plain text.
        asked.textContent = "You asked: " + question;
        text.textContent = result.data.answer;
        answerBox.hidden = false;
        field.value = "";
        updateCount();
      })
      .catch(function () {
        showError("Couldn't reach the site. Check your connection and try again.");
      })
      .then(function () {
        send.disabled = false;
        box.classList.remove("ask-busy");
        send.querySelector("span").textContent = "Ask";
      });
  });
})();
