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


class ProviderError(Exception):
    """A provider couldn't answer (down, too busy, bad key, empty reply...)."""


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
                     "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                reply = json.load(response)
        except urllib.error.HTTPError as error:
            # 401 = bad key, 429 = rate limit or daily allowance used up, 5xx = their side.
            raise ProviderError(f"{self.name} answered HTTP {error.code}") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as error:
            raise ProviderError(f"{self.name} unreachable: {type(error).__name__}") from None

        try:
            answer = reply["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError(f"{self.name} sent a reply in an unexpected shape") from None
        if not answer or not answer.strip():
            raise ProviderError(f"{self.name} sent an empty answer")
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
    return OpenAICompatible(
        "cloudflare",
        f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1/chat/completions",
        token,
        env.get("CLOUDFLARE_MODEL", "@cf/google/gemma-4-26b-a4b-it"),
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
            log.warning("ask: %s", error)
    raise ProviderError("no provider could answer")
