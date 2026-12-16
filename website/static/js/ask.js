/* "Ask about this planet": sends the question to the server and shows the answer.

   The box is in the page's HTML but starts hidden, so visitors without
   JavaScript never see a box that can't work. This script un-hides it.
   The question goes to POST /planet/<slug>/ask as JSON (see website/ask.py).
   Nothing is stored in the browser: no cookies, no local storage.

   Voice (optional, see the bottom half): a "Speak" button types a spoken
   question into the box, and a "Listen" button reads the answer aloud. Both
   use the browser's built-in Web Speech API, so no audio ever reaches our
   server. Each button only appears if the browser really has that feature. */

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

  var MAX_LENGTH = 300;  // the same cap as the textarea's maxlength and ask.py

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
    voice.stopListening();
    voice.stopSpeaking();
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
        voice.answerShown();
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
  /* ---------------- Voice ----------------

     Speak: SpeechRecognition (Chrome, Edge, Safari and Android browsers call
     it webkitSpeechRecognition). The browser records, sends the audio to its
     own speech service, and hands back text, which goes into the question box
     for the visitor to check and send. It never sends the question by itself.

     Listen: speechSynthesis, the browser's text-to-speech. Firefox has this
     one too, so Firefox visitors get Listen but no Speak button. */

  var voice = setUpVoice();

  function setUpVoice() {
    var mic = box.querySelector(".ask-mic");
    var micLabel = box.querySelector(".ask-mic-label");
    var status = box.querySelector(".ask-voice-status");
    var note = box.querySelector(".ask-voice-note");
    var listen = box.querySelector(".ask-listen");
    var listenLabel = box.querySelector(".ask-listen-label");

    var Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    // Browsers only allow the microphone on secure (https) pages.
    var canHear = !!(Recognition && mic && window.isSecureContext !== false);
    var canSpeak = !!(window.speechSynthesis && window.SpeechSynthesisUtterance && listen);

    var recognizer = null;
    var listening = false;
    var heardSomething = false;
    var problem = false;
    var cutShort = false;
    var before = "";        // what was already in the box when listening started
    var safetyTimer = null;

    function say(message, isProblem) {
      status.textContent = message;
      status.classList.toggle("is-problem", !!isProblem);
      status.hidden = !message;
    }

    function setListening(on) {
      listening = on;
      mic.setAttribute("aria-pressed", on ? "true" : "false");
      micLabel.textContent = on ? "Stop" : "Speak";
      mic.setAttribute("aria-label", on ? "Stop voice typing" : "Speak your question");
      clearTimeout(safetyTimer);
    }

    // Put the spoken words after anything already typed, within 300 characters.
    function fill(spoken) {
      spoken = spoken.replace(/\s+/g, " ").trim();
      if (!spoken) return false;
      spoken = spoken.charAt(0).toUpperCase() + spoken.slice(1);
      var joined = before ? before.replace(/\s+$/, "") + " " + spoken : spoken;
      var trimmed = joined.length > MAX_LENGTH;
      field.value = joined.slice(0, MAX_LENGTH);
      updateCount();
      return trimmed;
    }

    // What each SpeechRecognition error code means for the visitor.
    var MESSAGES = {
      "not-allowed": "Microphone access is blocked. Allow it for this site in your browser's settings, or type your question.",
      "service-not-allowed": "Voice typing is turned off in this browser. On an iPhone or iPad, turn on Dictation in Settings > General > Keyboard. Or type your question.",
      "no-speech": "Didn't catch anything. Press Speak and try again, a little closer to the mic.",
      "audio-capture": "No microphone found. Plug one in or type your question.",
      "network": "Your browser's speech service couldn't be reached. Check your connection, or type your question.",
      "language-not-supported": "Voice typing doesn't support your browser's language here. Type your question instead."
    };

    function startListening() {
      stopSpeaking();
      recognizer = new Recognition();
      // The visitor's own language; the AI answers whatever language it's asked in.
      recognizer.lang = navigator.language || document.documentElement.lang || "en-US";
      recognizer.interimResults = true;   // words appear as they're spoken
      recognizer.continuous = false;      // stop at the first pause, like a dictation key
      recognizer.maxAlternatives = 1;

      before = field.value;
      heardSomething = false;
      problem = false;
      cutShort = false;

      recognizer.onresult = function (event) {
        // Rebuild the whole phrase each time: interim words get corrected
        // as the browser hears more.
        var spoken = "";
        for (var i = 0; i < event.results.length; i++) {
          spoken += event.results[i][0].transcript;
        }
        if (spoken.trim()) heardSomething = true;
        cutShort = fill(spoken);
      };

      recognizer.onerror = function (event) {
        if (event.error === "aborted") return;   // we stopped it ourselves
        problem = true;
        say(MESSAGES[event.error] || "Voice typing stopped unexpectedly. Try again or type your question.", true);
      };

      recognizer.onend = function () {
        setListening(false);
        recognizer = null;
        if (problem) return;
        if (heardSomething) {
          say(cutShort ? "Got it, but that was long, so it was cut to 300 characters. Check it, then press Ask."
                       : "Got it. Check the question, then press Ask.", cutShort);
          field.focus();
        } else {
          say(MESSAGES["no-speech"], true);
        }
      };

      try {
        recognizer.start();
      } catch (error) {   // e.g. already running in another tab on some browsers
        recognizer = null;
        say("Voice typing couldn't start. Try again or type your question.", true);
        return;
      }
      setListening(true);
      say("Listening… ask your question, then pause.");
      // Some browsers (older Safari on iPhone) can forget to stop; never
      // leave the mic on for more than 20 seconds.
      safetyTimer = setTimeout(stopListening, 20000);
    }

    function stopListening() {
      if (!recognizer) return;
      // stop() keeps what was heard so far; abort() is only for leaving the page.
      try { recognizer.stop(); } catch (error) { /* already stopped */ }
    }

    if (canHear) {
      mic.hidden = false;
      note.hidden = false;
      mic.setAttribute("aria-label", "Speak your question");
      mic.addEventListener("click", function () {
        if (listening) stopListening(); else startListening();
      });
      // Escape stops listening from anywhere in the box.
      box.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && listening) stopListening();
      });
      // Typing takes over: clear the "Got it" line once the visitor edits.
      field.addEventListener("input", function () {
        if (!listening && !status.classList.contains("is-problem")) say("");
      });
    }

    /* ---- Listen ---- */

    var speaking = false;
    var watch = null;

    function setSpeaking(on) {
      speaking = on;
      listen.setAttribute("aria-pressed", on ? "true" : "false");
      listenLabel.textContent = on ? "Stop" : "Listen";
      listen.setAttribute("aria-label", on ? "Stop reading the answer" : "Listen to the answer");
      clearInterval(watch);
      if (on) {
        // Safari sometimes never fires "end", so also watch the speaker.
        watch = setInterval(function () {
          if (!window.speechSynthesis.speaking && !window.speechSynthesis.pending) setSpeaking(false);
        }, 500);
      }
    }

    // Chrome cuts off any single utterance after about 15 seconds, so the
    // answer is read one sentence (or one short chunk) at a time.
    function chunks(textToRead) {
      var sentences = textToRead.match(/[^.!?\n]+[.!?]*[\s\n]*/g) || [textToRead];
      var out = [];
      sentences.forEach(function (sentence) {
        sentence = sentence.trim();
        while (sentence.length > 200) {
          var cut = sentence.lastIndexOf(" ", 200);
          if (cut < 50) cut = 200;
          out.push(sentence.slice(0, cut));
          sentence = sentence.slice(cut).trim();
        }
        if (sentence) out.push(sentence);
      });
      return out;
    }

    function startSpeaking() {
      stopListening();
      var synth = window.speechSynthesis;
      synth.cancel();
      var parts = chunks(text.textContent);
      if (!parts.length) return;
      var failed = false;
      parts.forEach(function (part, index) {
        var utterance = new SpeechSynthesisUtterance(part);
        utterance.lang = document.documentElement.lang || "en";
        if (index === parts.length - 1) utterance.onend = function () { setSpeaking(false); };
        utterance.onerror = function (event) {
          if (failed || event.error === "interrupted" || event.error === "canceled") return;
          failed = true;
          synth.cancel();
          setSpeaking(false);
          showError("Your browser couldn't read this aloud. It may not have a voice installed.");
        };
        synth.speak(utterance);
      });
      setSpeaking(true);
    }

    function stopSpeaking() {
      if (!canSpeak || !speaking) return;
      window.speechSynthesis.cancel();
      setSpeaking(false);
    }

    if (canSpeak) {
      listen.setAttribute("aria-label", "Listen to the answer");
      listen.addEventListener("click", function () {
        if (speaking) stopSpeaking(); else startSpeaking();
      });
    }

    // Leaving the page: let go of the mic and stop talking.
    window.addEventListener("pagehide", function () {
      if (recognizer) { try { recognizer.abort(); } catch (error) { /* gone */ } }
      if (canSpeak) window.speechSynthesis.cancel();
    });
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) stopListening();
    });

    return {
      stopListening: stopListening,
      stopSpeaking: stopSpeaking,
      answerShown: function () {
        if (canSpeak) listen.hidden = false;
        say("");
      }
    };
  }
})();
