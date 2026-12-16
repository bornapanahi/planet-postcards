"""
Tests for voice in "Ask about this planet": the Speak (mic) and Listen buttons.

Both use the browser's own Web Speech API, so there is no server code to
test. Instead:

- The first tests check the page and the script (always run).
- The browser tests open the real page in headless Chromium with Playwright
  and replace the browser's speech recognizer and speaker with fakes we
  control, so they can act out "the visitor said this", "permission denied"
  and so on. They are skipped if Playwright isn't installed, so the normal
  test run needs nothing extra. To run them too:

      pip install playwright
      playwright install chromium
      python -m unittest tests.test_voice

Real microphones and real speech services can't be tested this way; that
part is checked by hand (see the checklist in the voice guide).
"""

import tempfile
import threading
import unittest
from pathlib import Path

from werkzeug.serving import make_server

from pipeline import update_data
from website import ai, create_app

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # Playwright is optional
    sync_playwright = None

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
SCRIPT = Path(__file__).parent.parent / "website" / "static" / "js" / "ask.js"


def build_app(tmp):
    db_path = Path(tmp) / "planets.db"
    update_data.load(update_data.clean_rows(SAMPLE), SAMPLE, "2026-12-13T12:00:00+00:00",
                     db_path=db_path, min_planets=1)
    return create_app({"TESTING": True, "DATABASE": str(db_path),
                       "ASK_USAGE_DB": str(Path(tmp) / "usage.db"),
                       "AI_PROVIDERS": [ai.FakeProvider()]})


class VoiceMarkupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.client = build_app(self.tmp.name).test_client()
        self.html = self.client.get("/planet/kepler-22-b").get_data(as_text=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_mic_and_listen_start_hidden(self):
        # Hidden in the HTML; only the script shows them, and only if the
        # browser supports them.
        self.assertIn('class="ask-mic" aria-pressed="false" aria-describedby="ask-voice-note" hidden', self.html)
        self.assertIn('class="ask-listen" aria-pressed="false" hidden', self.html)
        self.assertIn('class="ask-voice-status" aria-live="polite" hidden', self.html)

    def test_honest_note_about_the_speech_service(self):
        self.assertIn("Voice typing uses your browser's own speech service", self.html)
        self.assertIn("never receives or keeps your voice", self.html)

    def test_about_page_mentions_web_speech_api(self):
        about = self.client.get("/about").get_data(as_text=True)
        self.assertIn("Web Speech API", about)


class VoiceScriptTests(unittest.TestCase):
    script = SCRIPT.read_text(encoding="utf-8")

    def test_feature_detects_both_names(self):
        self.assertIn("window.SpeechRecognition || window.webkitSpeechRecognition", self.script)
        self.assertIn("window.speechSynthesis && window.SpeechSynthesisUtterance", self.script)

    def test_every_error_code_has_a_friendly_message(self):
        for code in ("not-allowed", "service-not-allowed", "no-speech", "audio-capture",
                     "network", "language-not-supported"):
            self.assertIn(f'"{code}"', self.script)

    def test_nothing_is_stored_in_the_browser(self):
        for storage in ("localStorage", "sessionStorage", "document.cookie", "indexedDB"):
            self.assertNotIn(storage, self.script)


@unittest.skipIf(sync_playwright is None, "Playwright not installed")
class VoiceBrowserTests(unittest.TestCase):
    """The real page in headless Chromium, with fake speech objects."""

    # A stand-in for SpeechRecognition. Tests drive it through window.fakeMic.
    FAKE_RECOGNIZER = """
    (() => {
      class FakeRecognition {
        constructor() { window.fakeMic.last = this; this.started = false; }
        start() { this.started = true; window.fakeMic.starts++; }
        stop() { this.started = false; setTimeout(() => this.onend && this.onend(), 0); }
        abort() { this.started = false; }
      }
      window.fakeMic = {
        starts: 0,
        say(words, final) {
          const result = [{ transcript: words }];
          result.isFinal = !!final;
          this.last.onresult({ results: [result] });
        },
        fail(code) { this.last.onerror({ error: code }); this.last.onend(); },
        end() { this.last.onend(); },
      };
      delete window.SpeechRecognition;
      window.%s = FakeRecognition;
    })();
    """

    NO_RECOGNIZER = """
    delete window.SpeechRecognition;
    delete window.webkitSpeechRecognition;
    Object.defineProperty(window, 'webkitSpeechRecognition', { value: undefined });
    """

    FAKE_SPEAKER = """
    (() => {
      window.spoken = [];
      const synth = {
        speaking: false, pending: false,
        speak(u) { window.spoken.push(u.text); this.speaking = true; synth.queue.push(u); },
        cancel() { this.speaking = false; synth.queue = []; },
        queue: [],
        finish() { const q = synth.queue; synth.queue = []; this.speaking = false;
                   q.forEach(u => u.onend && u.onend()); },
      };
      Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true });
    })();
    """

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server = make_server("127.0.0.1", 0, build_app(cls.tmp.name))
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/planet/kepler-22-b"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()
        cls.server.shutdown()
        cls.tmp.cleanup()

    def open(self, *scripts):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        for script in scripts:
            context.add_init_script(script)
        page = context.new_page()
        page.goto(self.url)
        page.wait_for_selector("section.ask:not([hidden])")
        return page

    def with_mic(self, name="webkitSpeechRecognition"):
        return self.FAKE_RECOGNIZER % name

    # ---- Speak ----

    def test_no_mic_where_the_browser_cannot_listen(self):
        page = self.open(self.NO_RECOGNIZER)
        self.assertTrue(page.locator(".ask-mic").is_hidden())
        self.assertTrue(page.locator(".ask-voice-note").is_hidden())
        # The rest of the box still works.
        self.assertTrue(page.locator(".ask-send").is_visible())

    def test_mic_shows_with_either_name(self):
        for name in ("webkitSpeechRecognition", "SpeechRecognition"):
            with self.subTest(name=name):
                page = self.open(self.with_mic(name))
                self.assertTrue(page.locator(".ask-mic").is_visible())
                self.assertTrue(page.locator(".ask-voice-note").is_visible())

    def test_speaking_fills_the_box_and_shows_listening_state(self):
        page = self.open(self.with_mic())
        mic = page.locator(".ask-mic")
        self.assertEqual(mic.get_attribute("aria-label"), "Speak your question")
        mic.click()
        self.assertEqual(mic.get_attribute("aria-pressed"), "true")
        self.assertEqual(mic.inner_text().strip(), "Stop")
        self.assertIn("Listening", page.locator(".ask-voice-status").inner_text())

        page.evaluate("fakeMic.say('could it have')")
        self.assertEqual(page.input_value("#ask-question"), "Could it have")
        page.evaluate("fakeMic.say('could it have liquid water', true)")
        page.evaluate("fakeMic.end()")

        self.assertEqual(page.input_value("#ask-question"), "Could it have liquid water")
        self.assertEqual(page.locator("[data-ask-count]").inner_text(), "26")
        self.assertEqual(mic.get_attribute("aria-pressed"), "false")
        self.assertIn("Got it", page.locator(".ask-voice-status").inner_text())
        # It never sends the question by itself.
        self.assertTrue(page.locator(".ask-answer").is_hidden())

    def test_spoken_words_go_after_typed_words(self):
        page = self.open(self.with_mic())
        page.fill("#ask-question", "Hello.")
        page.click(".ask-mic")
        page.evaluate("fakeMic.say('is it hot', true); fakeMic.end()")
        self.assertEqual(page.input_value("#ask-question"), "Hello. Is it hot")

    def test_long_speech_is_cut_to_300_characters(self):
        page = self.open(self.with_mic())
        page.click(".ask-mic")
        page.evaluate("fakeMic.say('word '.repeat(100), true); fakeMic.end()")
        self.assertEqual(len(page.input_value("#ask-question")), 300)
        self.assertIn("cut to 300 characters", page.locator(".ask-voice-status").inner_text())

    def test_clicking_again_or_escape_stops(self):
        page = self.open(self.with_mic())
        mic = page.locator(".ask-mic")
        mic.click()
        page.evaluate("fakeMic.say('how far')")
        mic.click()
        page.wait_for_function("document.querySelector('.ask-mic').getAttribute('aria-pressed') === 'false'")
        self.assertEqual(page.input_value("#ask-question"), "How far")

        mic.click()
        page.keyboard.press("Escape")
        page.wait_for_function("document.querySelector('.ask-mic').getAttribute('aria-pressed') === 'false'")

    def test_friendly_messages_for_errors(self):
        cases = {
            "not-allowed": "Microphone access is blocked",
            "service-not-allowed": "turn on Dictation",
            "no-speech": "Didn't catch anything",
            "audio-capture": "No microphone found",
            "network": "couldn't be reached",
            "something-new": "stopped unexpectedly",
        }
        for code, words in cases.items():
            with self.subTest(code=code):
                page = self.open(self.with_mic())
                page.click(".ask-mic")
                page.evaluate(f"fakeMic.fail('{code}')")
                status = page.locator(".ask-voice-status")
                self.assertIn(words, status.inner_text())
                self.assertIn("is-problem", status.get_attribute("class"))
                self.assertEqual(page.locator(".ask-mic").get_attribute("aria-pressed"), "false")

    def test_silence_without_an_error_is_explained(self):
        page = self.open(self.with_mic())
        page.click(".ask-mic")
        page.evaluate("fakeMic.end()")
        self.assertIn("Didn't catch anything", page.locator(".ask-voice-status").inner_text())

    def test_mic_works_by_keyboard(self):
        page = self.open(self.with_mic())
        page.focus(".ask-mic")
        page.keyboard.press("Enter")
        self.assertEqual(page.locator(".ask-mic").get_attribute("aria-pressed"), "true")

    # ---- Listen ----

    def ask_a_question(self, page):
        page.fill("#ask-question", "Is it hot? Tell me more.")
        page.click(".ask-send")
        page.wait_for_selector(".ask-answer:not([hidden])")

    def test_listen_reads_the_answer_in_sentences(self):
        page = self.open(self.FAKE_SPEAKER)
        listen = page.locator(".ask-listen")
        self.assertTrue(listen.is_hidden())
        self.ask_a_question(page)
        self.assertTrue(listen.is_visible())
        listen.click()
        self.assertEqual(listen.get_attribute("aria-pressed"), "true")
        spoken = page.evaluate("window.spoken")
        self.assertGreater(len(spoken), 1)
        self.assertTrue(all(len(part) <= 200 for part in spoken))
        # Every word is read, in order.
        self.assertEqual("".join(spoken).replace(" ", ""),
                         page.locator(".ask-text").inner_text().replace(" ", ""))
        page.evaluate("speechSynthesis.finish()")
        self.assertEqual(listen.get_attribute("aria-pressed"), "false")
        self.assertEqual(listen.inner_text().strip(), "Listen")

    def test_listen_button_stops_reading(self):
        page = self.open(self.FAKE_SPEAKER)
        self.ask_a_question(page)
        page.click(".ask-listen")
        page.click(".ask-listen")
        self.assertEqual(page.locator(".ask-listen").get_attribute("aria-pressed"), "false")
        self.assertFalse(page.evaluate("speechSynthesis.speaking"))

    def test_no_listen_button_where_the_browser_cannot_speak(self):
        page = self.open("Object.defineProperty(window, 'speechSynthesis', { value: undefined });")
        self.ask_a_question(page)
        self.assertTrue(page.locator(".ask-listen").is_hidden())


if __name__ == "__main__":
    unittest.main()
