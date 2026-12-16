"""
The AI providers behind "Ask about this planet".

The rest of the site only ever calls one function, ask(), which takes a
planet's facts and a question and returns an answer. Which company's model
answers is decided here, from environment variables, so swapping provider
is a settings change, not a code change:

    AI_PROVIDER   the first choice   (default "cloudflare")
    AI_FALLBACK   tried if the first one fails (default "groq")
                  Either can be "off". "fake" is a pretend provider for
                  trying the box on your own PC without any keys.

Each provider also needs its own secret keys (see PROVIDERS below). Keys
are read from the server's environment (Render's "Environment" settings,
or your terminal on your PC). They are never in the repo and never sent
to the browser. A provider without its keys is simply skipped, and if no
provider has keys, the box doesn't appear on the site at all.

Cloudflare Workers AI and Groq both speak the "OpenAI-compatible" chat
format: the same JSON request and response shape that OpenAI's API made
popular. So one class, OpenAICompatible, talks to both; only the address,
the key and the model name differ. A provider with a different format
(Google Gemini's native API, for example) would be one more small class with the
same ask() method, added to PROVIDERS.

HTTP is done with urllib, from Python's standard library, so this needs
no extra packages.
"""

import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger(__name__)

# Answers stay short: about 250 tokens (roughly 180 words) at most.
MAX_ANSWER_TOKENS = 250
# How long to wait for a provider before giving up and trying the next one.
TIMEOUT_SECONDS = 20


# Who we are, in the User-Agent header. Without one, urllib announces itself
# as "Python-urllib/3.x", which some API firewalls block as a bot.
USER_AGENT = "PlanetPostcards/1.0 (+https://github.com/bornapanahi/planet-postcards)"

# Why a provider failed, sorted into four kinds, so the server log says at a
# glance whether to wait it out or fix a setting:
MISCONFIGURED = "misconfigured"  # wrong key, account ID, permission or model name: fix on Render
LIMIT = "limit"                  # 429: too many requests, or today's free allowance is used up
DOWN = "down"                    # 5xx, timeout, no connection: their side, it passes
BAD_REPLY = "bad reply"          # it answered, but with no usable text


class ProviderError(Exception):
    """A provider couldn't answer (down, too busy, bad key, empty reply...).

    kind is one of the four kinds above. The message holds only safe
    details (provider name, HTTP status, error codes), never the question,
    the answer or a key, because it goes into the server log.
    """

    def __init__(self, message, kind=DOWN):
        super().__init__(message)
        self.kind = kind


def _kind_for_status(status):
    if status == 429:
        return LIMIT
    if status >= 500:
        return DOWN
    # 400 bad request (e.g. unknown model), 401 bad key, 403 missing
    # permission or wrong account, 404 wrong address or model.
    return MISCONFIGURED


def _error_codes(error):
    """The numeric error codes in a provider's error reply, if any.

    Cloudflare replies {"errors": [{"code": 10000, "message": ...}]};
    OpenAI-style APIs reply {"error": {"code": "...", "type": ...}}.
    Only the codes are kept (short, safe to log), never the message text.
    """
    try:
        body = json.loads(error.read(4000) or b"{}")
    except (ValueError, OSError, AttributeError):
        return ""
    codes = []
    if isinstance(body, dict):
        for item in body.get("errors") or []:
            if isinstance(item, dict) and item.get("code") is not None:
                codes.append(str(item["code"]))
        detail = body.get("error")
        if isinstance(detail, dict):
            for key in ("code", "type"):
                if isinstance(detail.get(key), (str, int)):
                    codes.append(str(detail[key])[:40])
    return ",".join(codes[:5])


class OpenAICompatible:
    """Any provider with an OpenAI-style /chat/completions endpoint."""

    def __init__(self, name, url, api_key, model, extra=None, max_tokens=MAX_ANSWER_TOKENS):
        self.name = name
        self.url = url
        self.api_key = api_key
        self.model = model
        self.extra = extra or {}          # provider-specific request options
        self.max_tokens = max_tokens

    def ask(self, system_prompt, question):
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question},
            ],
            "max_tokens": self.max_tokens,
            "temperature": 0.2,   # low = sticks closely to the facts it was given
            **self.extra,
        }
        request = urllib.request.Request(
            self.url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json",
                     "User-Agent": USER_AGENT},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                reply = json.load(response)
        except urllib.error.HTTPError as error:
            codes = _error_codes(error)
            kind = _kind_for_status(error.code)
            raise ProviderError(
                f"{self.name} [{kind}] answered HTTP {error.code}"
                + (f", error codes {codes}" if codes else "")
                + f" (model {self.model})", kind) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ProviderError(f"{self.name} [{DOWN}] unreachable: {type(error).__name__}", DOWN) from None
        except ValueError:
            raise ProviderError(f"{self.name} [{BAD_REPLY}] sent a reply that isn't JSON", BAD_REPLY) from None

        try:
            choice = reply["choices"][0]
            answer = choice["message"].get("content")
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError(f"{self.name} [{BAD_REPLY}] sent a reply in an unexpected shape",
                                BAD_REPLY) from None
        if not isinstance(answer, str) or not answer.strip():
            # Usually a "thinking" model that spent the whole token budget
            # thinking (finish_reason "length") and never wrote the answer.
            raise ProviderError(
                f"{self.name} [{BAD_REPLY}] sent an empty answer "
                f"(finish_reason {choice.get('finish_reason')}, model {self.model})", BAD_REPLY)
        return answer.strip()


class FakeProvider:
    """A pretend provider for tests and for trying the box without keys.

    It doesn't call anything: it just shows which planet it was given and
    echoes the question, so you can see the whole round trip work.
    """

    name = "fake"

    def ask(self, system_prompt, question):
        planet_line = next((line for line in system_prompt.splitlines()
                            if line.startswith("Planet:")), "Planet: unknown")
        return (f"(Test answer from the fake provider.) You asked: \"{question}\". "
                f"I was given the NASA data for {planet_line[len('Planet: '):]}.")


def _cloudflare(env):
    account, token = env.get("CLOUDFLARE_ACCOUNT_ID"), env.get("CLOUDFLARE_API_TOKEN")
    if not (account and token):
        return None
    account, token = account.strip(), token.strip()   # a stray space from copy-paste breaks both
    model = env.get("CLOUDFLARE_MODEL", "").strip() or "@cf/google/gemma-4-26b-a4b-it"
    extra = {}
    if "gemma-4" in model:
        # Gemma 4 "thinks" before it answers, and on Workers AI thinking is
        # on by default. The thinking uses up max_tokens, so a short budget
        # ran out before any answer was written: every reply came back
        # empty. The answers here are short lookups, so switch thinking off.
        extra["chat_template_kwargs"] = {"enable_thinking": False}
    return OpenAICompatible(
        "cloudflare",
        f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions",
        token,
        model,
        extra=extra,
        # Some room to spare in case a model thinks anyway. The rules in
        # ask.py still keep the answer itself to about 120 words.
        max_tokens=MAX_ANSWER_TOKENS + 400,
    )


def _groq(env):
    key = env.get("GROQ_API_KEY")
    if not key:
        return None
    return OpenAICompatible(
        "groq",
        "https://api.groq.com/openai/v1/chat/completions",
        key,
        env.get("GROQ_MODEL", "openai/gpt-oss-120b"),
        # gpt-oss "thinks" before it answers, and that thinking counts
        # toward max_tokens. Keep it brief, and leave room for both.
        extra={"reasoning_effort": "low", "include_reasoning": False},
        max_tokens=MAX_ANSWER_TOKENS + 400,
    )


def _fake(env):
    return FakeProvider()


# name -> function that builds the provider from the environment,
# or returns None when its keys are missing.
PROVIDERS = {"cloudflare": _cloudflare, "groq": _groq, "fake": _fake}


def providers_from_env(env=None):
    """The providers to try, in order: [first choice, fallback], minus any
    that are switched off or have no keys. An empty list means the box is off."""
    env = os.environ if env is None else env
    chosen = [env.get("AI_PROVIDER", "cloudflare"), env.get("AI_FALLBACK", "groq")]
    result = []
    for name in chosen:
        name = (name or "off").strip().lower()
        if name == "off" or name not in PROVIDERS or any(p.name == name for p in result):
            continue
        provider = PROVIDERS[name](env)
        if provider is not None:
            result.append(provider)
    return result


def ask(providers, system_prompt, question):
    """Ask each provider in turn until one answers.

    Returns (answer, provider name). Raises ProviderError if all fail.
    Only the provider's name and the kind of failure are logged, never the
    question or the answer.
    """
    for provider in providers:
        try:
            return provider.ask(system_prompt, question), provider.name
        except ProviderError as error:
            if error.kind == MISCONFIGURED:
                log.error("ask: %s. This is a settings problem, not an outage: check the "
                          "provider's keys, account ID and model name on Render.", error)
            else:
                log.warning("ask: %s", error)
    raise ProviderError("no provider could answer")
