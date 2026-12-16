"""
Tests for "Ask about this planet" (website/ai.py, ask_limits.py, ask.py).

No test talks to a real AI: they use the fake provider, or replace the
network call (urlopen) with a stand-in that returns a canned reply.
"""

import io
import json
import sqlite3
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from pipeline import update_data
from website import ai, ask, create_app, db
from website.ask_limits import UsageCounter

SAMPLE = Path(__file__).parent / "sample_pscomppars.csv"
QUESTION = "Could I stand on it?"


class FakeResponse(io.BytesIO):
    """What urlopen returns: a file-like object we can read JSON from."""
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def chat_reply(text):
    return FakeResponse(json.dumps({"choices": [{"message": {"content": text}}]}).encode())


class BrokenProvider:
    name = "broken"

    def ask(self, system_prompt, question):
        raise ai.ProviderError("broken is down")


class ProviderChoiceTests(unittest.TestCase):
    def test_no_keys_means_no_providers_and_the_box_is_off(self):
        self.assertEqual(ai.providers_from_env({}), [])

    def test_cloudflare_first_then_groq(self):
        env = {"CLOUDFLARE_ACCOUNT_ID": "acc", "CLOUDFLARE_API_TOKEN": "tok", "GROQ_API_KEY": "gk"}
        providers = ai.providers_from_env(env)
        self.assertEqual([p.name for p in providers], ["cloudflare", "groq"])
        self.assertIn("/accounts/acc/ai/v1/chat/completions", providers[0].url)
        self.assertEqual(providers[0].model, "@cf/google/gemma-4-26b-a4b-it")

    def test_provider_without_keys_is_skipped(self):
        providers = ai.providers_from_env({"GROQ_API_KEY": "gk"})
        self.assertEqual([p.name for p in providers], ["groq"])

    def test_env_vars_swap_the_order_or_switch_one_off(self):
        env = {"CLOUDFLARE_ACCOUNT_ID": "acc", "CLOUDFLARE_API_TOKEN": "tok", "GROQ_API_KEY": "gk",
               "AI_PROVIDER": "groq", "AI_FALLBACK": "off"}
        self.assertEqual([p.name for p in ai.providers_from_env(env)], ["groq"])

    def test_cloudflare_gemma_has_thinking_off_and_room_to_answer(self):
        cloudflare = ai.providers_from_env({"CLOUDFLARE_ACCOUNT_ID": " acc \n",
                                            "CLOUDFLARE_API_TOKEN": " tok "})[0]
        self.assertEqual(cloudflare.extra, {"chat_template_kwargs": {"enable_thinking": False}})
        self.assertGreater(cloudflare.max_tokens, ai.MAX_ANSWER_TOKENS)
        # Stray spaces from copy-paste are trimmed.
        self.assertIn("/accounts/acc/ai/v1/", cloudflare.url)
        self.assertEqual(cloudflare.api_key, "tok")
        other = ai.providers_from_env({"CLOUDFLARE_ACCOUNT_ID": "a", "CLOUDFLARE_API_TOKEN": "t",
                                       "CLOUDFLARE_MODEL": "@cf/meta/llama-3.3-70b-instruct-fp8-fast"})[0]
        self.assertEqual(other.extra, {})

    def test_model_can_be_changed_without_code(self):
        env = {"GROQ_API_KEY": "gk", "GROQ_MODEL": "some/other-model"}
        self.assertEqual(ai.providers_from_env(env)[0].model, "some/other-model")


class OpenAICompatibleTests(unittest.TestCase):
    def setUp(self):
        self.provider = ai.OpenAICompatible("test", "https://example.test/v1/chat/completions",
                                            "secret-key", "test-model")

    def test_sends_the_openai_shape_and_reads_the_answer(self):
        with mock.patch("urllib.request.urlopen", return_value=chat_reply(" It's 2.1x Earth's size. ")) as urlopen:
            answer = self.provider.ask("RULES", QUESTION)
        self.assertEqual(answer, "It's 2.1x Earth's size.")
        request = urlopen.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual(body["model"], "test-model")
        self.assertEqual(body["messages"][0], {"role": "system", "content": "RULES"})
        self.assertEqual(body["messages"][1], {"role": "user", "content": QUESTION})
        self.assertEqual(body["max_tokens"], ai.MAX_ANSWER_TOKENS)
        self.assertEqual(request.get_header("Authorization"), "Bearer secret-key")

    def test_http_error_becomes_provider_error(self):
        error = urllib.error.HTTPError("u", 429, "Too Many Requests", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaisesRegex(ai.ProviderError, "429"):
                self.provider.ask("RULES", QUESTION)

    def test_timeout_becomes_provider_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(ai.ProviderError):
                self.provider.ask("RULES", QUESTION)

    def test_empty_answer_is_an_error_not_a_blank_box(self):
        with mock.patch("urllib.request.urlopen", return_value=chat_reply("   ")):
            with self.assertRaises(ai.ProviderError):
                self.provider.ask("RULES", QUESTION)

    def test_sends_a_user_agent(self):
        with mock.patch("urllib.request.urlopen", return_value=chat_reply("Hi")) as urlopen:
            self.provider.ask("RULES", QUESTION)
        self.assertEqual(urlopen.call_args.args[0].get_header("User-agent"), ai.USER_AGENT)

    def test_failures_are_sorted_into_kinds(self):
        for status, kind in [(401, ai.MISCONFIGURED), (403, ai.MISCONFIGURED), (400, ai.MISCONFIGURED),
                             (429, ai.LIMIT), (500, ai.DOWN), (503, ai.DOWN)]:
            body = io.BytesIO(json.dumps({"errors": [{"code": 10000, "message": "Authentication error"}]}).encode())
            error = urllib.error.HTTPError("u", status, "x", {}, body)
            with mock.patch("urllib.request.urlopen", side_effect=error):
                with self.assertRaises(ai.ProviderError) as caught:
                    self.provider.ask("RULES", QUESTION)
            self.assertEqual(caught.exception.kind, kind)
            self.assertIn(f"HTTP {status}", str(caught.exception))
            self.assertIn("10000", str(caught.exception))
            # Codes only: the provider's message text stays out of the log.
            self.assertNotIn("Authentication error", str(caught.exception))
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(ai.ProviderError) as caught:
                self.provider.ask("RULES", QUESTION)
        self.assertEqual(caught.exception.kind, ai.DOWN)

    def test_thinking_only_reply_is_a_bad_reply(self):
        reply = FakeResponse(json.dumps({"choices": [{"message": {"content": None, "reasoning_content": "hmm"},
                                                      "finish_reason": "length"}]}).encode())
        with mock.patch("urllib.request.urlopen", return_value=reply):
            with self.assertRaises(ai.ProviderError) as caught:
                self.provider.ask("RULES", QUESTION)
        self.assertEqual(caught.exception.kind, ai.BAD_REPLY)
        self.assertIn("length", str(caught.exception))

    def test_settings_problems_are_logged_as_errors(self):
        class Misconfigured:
            name = "cf"

            def ask(self, system_prompt, question):
                raise ai.ProviderError("cf [misconfigured] answered HTTP 401", ai.MISCONFIGURED)

        with self.assertLogs("website.ai", level="WARNING") as logs:
            with self.assertRaises(ai.ProviderError):
                ai.ask([Misconfigured(), BrokenProvider()], "Planet: X", QUESTION)
        self.assertTrue(logs.output[0].startswith("ERROR") and "settings problem" in logs.output[0])
        self.assertTrue(logs.output[1].startswith("WARNING"))

    def test_falls_back_to_the_next_provider(self):
        answer, name = ai.ask([BrokenProvider(), ai.FakeProvider()], "Planet: X", QUESTION)
        self.assertEqual(name, "fake")
        self.assertIn(QUESTION, answer)

    def test_all_failing_raises(self):
        with self.assertRaises(ai.ProviderError):
            ai.ask([BrokenProvider()], "Planet: X", QUESTION)


class UsageLimitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "usage.db"
        self.now = datetime(2026, 12, 14, 10, 0, 5, tzinfo=timezone.utc)
        self.counter = UsageCounter(self.path, site_per_day=6, visitor_per_day=4,
                                    visitor_per_min=2, clock=lambda: self.now)

    def tearDown(self):
        self.tmp.cleanup()

    def later(self, **kwargs):
        self.now += timedelta(**kwargs)

    def test_per_minute_limit(self):
        self.assertIsNone(self.counter.try_use("1.1.1.1"))
        self.assertIsNone(self.counter.try_use("1.1.1.1"))
        self.assertEqual(self.counter.try_use("1.1.1.1"), "minute")
        self.assertIsNone(self.counter.try_use("2.2.2.2"))   # someone else is fine
        self.later(minutes=1)
        self.assertIsNone(self.counter.try_use("1.1.1.1"))

    def test_per_visitor_daily_limit_and_midnight_reset(self):
        for _ in range(2):
            self.counter.try_use("1.1.1.1")
            self.counter.try_use("1.1.1.1")
            self.later(minutes=1)
        self.assertEqual(self.counter.try_use("1.1.1.1"), "visitor_day")
        self.now = datetime(2026, 12, 15, 0, 0, 1, tzinfo=timezone.utc)
        self.assertIsNone(self.counter.try_use("1.1.1.1"))

    def test_whole_site_daily_limit(self):
        for i in range(6):
            self.assertIsNone(self.counter.try_use(f"10.0.0.{i}"))
        self.assertEqual(self.counter.try_use("10.0.0.99"), "site_day")
        self.assertEqual(self.counter.site_count_today(), 6)

    def test_ip_addresses_are_never_stored(self):
        self.counter.try_use("203.0.113.7")
        dump = "\n".join(sqlite3.connect(self.path).iterdump())
        self.assertNotIn("203.0.113.7", dump)

    def test_old_days_and_salts_are_deleted(self):
        self.counter.try_use("1.1.1.1")
        self.now += timedelta(days=1)
        self.counter.try_use("1.1.1.1")
        connection = sqlite3.connect(self.path)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM salts").fetchone()[0], 1)
        self.assertEqual(connection.execute("SELECT COUNT(*) FROM daily").fetchone()[0], 1)


class AppTestCase(unittest.TestCase):
    """Builds a tiny planet database and an app using the fake provider."""
    providers = [ai.FakeProvider()]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp.name) / "planets.db"
        update_data.load(update_data.clean_rows(SAMPLE), SAMPLE, "2026-12-13T12:00:00+00:00",
                         db_path=db_path, min_planets=1)
        self.app = create_app({"TESTING": True, "DATABASE": str(db_path),
                               "ASK_USAGE_DB": str(Path(self.tmp.name) / "usage.db"),
                               "AI_PROVIDERS": list(self.providers)})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def post(self, question=QUESTION, slug="kepler-22-b", **headers):
        return self.client.post(f"/planet/{slug}/ask", json={"question": question}, headers=headers)


class FactSheetTests(AppTestCase):
    def test_sheet_has_the_page_facts_with_labels_and_sources(self):
        with self.app.app_context():
            sheet = ask.fact_sheet(db.get_planet("kepler-22-b"))
        self.assertIn("Planet: Kepler-22 b", sheet)
        self.assertIn("- Radius: 2.1x Earth's size. Radius: 2.1 Earth radii [measured; source: Kunimoto & Matthews 2020]", sheet)
        self.assertIn("[estimated", sheet)
        # Missing values are passed on as unknown, so the model can say so.
        self.assertIn("- Orbital eccentricity: unknown", sheet)

    def test_rules_tell_the_model_not_to_guess(self):
        self.assertIn("Use ONLY the fact sheet", ask.SYSTEM_RULES)
        self.assertIn("Don't guess", ask.SYSTEM_RULES)


class AskRouteTests(AppTestCase):
    def test_box_shows_on_planet_page(self):
        html = self.client.get("/planet/kepler-22-b").get_data(as_text=True)
        self.assertIn("Ask about Kepler-22 b", html)
        self.assertIn("No sign-up", html)
        self.assertIn("AI-generated", html)
        self.assertIn("js/ask.js", html)

    def test_question_gets_an_answer(self):
        response = self.post()
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["provider"], "fake")
        self.assertIn("Kepler-22 b", data["answer"])
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_empty_and_too_long_questions_are_refused(self):
        self.assertEqual(self.post("   ").status_code, 400)
        self.assertEqual(self.post("x" * 301).status_code, 400)
        self.assertEqual(self.post("x" * 300).status_code, 200)

    def test_unknown_planet(self):
        self.assertEqual(self.post(slug="kepler-999-z").status_code, 404)

    def test_other_websites_cannot_use_it(self):
        response = self.post(Origin="https://someone-else.example")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.post(Origin="http://localhost").status_code, 200)

    def test_rate_limit_answers_429_with_a_friendly_message(self):
        for _ in range(3):
            self.assertEqual(self.post().status_code, 200)
        response = self.post()
        self.assertEqual(response.status_code, 429)
        self.assertIn("minute", response.get_json()["error"])

    def test_question_text_is_never_logged(self):
        with self.assertLogs("website", level="INFO") as logs:
            self.post("my secret question about Kepler")
        self.assertTrue(any("answered by fake" in line for line in logs.output))
        self.assertFalse(any("secret" in line for line in logs.output))


class AllProvidersDownTests(AppTestCase):
    providers = [BrokenProvider()]

    def test_friendly_503(self):
        response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertIn("out of reach", response.get_json()["error"])


class NoKeysTests(AppTestCase):
    providers = []

    def test_box_is_hidden_and_route_is_off(self):
        html = self.client.get("/planet/kepler-22-b").get_data(as_text=True)
        self.assertNotIn("Ask about Kepler-22 b", html)
        self.assertNotIn("js/ask.js", html)
        self.assertEqual(self.post().status_code, 404)


if __name__ == "__main__":
    unittest.main()
