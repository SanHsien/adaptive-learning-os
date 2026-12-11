"""Opt-in tutor API transport with fixed provider destinations."""
import json
import os
import re
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

MAX_PROMPT = 24000
MAX_RESPONSE = 256000
TIMEOUT = 30
PROVIDERS = {
    "openai": ("OPENAI", "https://api.openai.com/v1/chat/completions"),
    "anthropic": ("ANTHROPIC", "https://api.anthropic.com/v1/messages"),
    "google": ("GEMINI", "https://generativelanguage.googleapis.com/v1beta/models/"),
}


class TutorError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def configured_providers(env=None):
    env = os.environ if env is None else env
    if env.get("LEARNFORGE_TUTOR_ENABLED") != "1":
        return []
    return [
        name for name, (prefix, _) in PROVIDERS.items()
        if env.get(prefix + "_API_KEY")
        and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", env.get(prefix + "_MODEL", ""))
    ]


def request_tutor(provider, prompt, *, env=None, opener=None):
    env = os.environ if env is None else env
    if provider not in configured_providers(env):
        raise TutorError("Tutor provider is unavailable.")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT:
        raise TutorError("Invalid tutor prompt.")
    prefix, url = PROVIDERS[provider]
    model = env[prefix + "_MODEL"]
    key = env[prefix + "_API_KEY"]
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if provider == "openai":
        headers["Authorization"] = "Bearer " + key
        body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_completion_tokens": 1024}
    elif provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        body = {"model": model, "max_tokens": 1024, "messages": [{"role": "user", "content": prompt}]}
    else:
        url += model + ":generateContent"
        headers["x-goog-api-key"] = key
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"maxOutputTokens": 1024}}
    opener = opener or build_opener(ProxyHandler({}), NoRedirect())
    try:
        request = Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        with opener.open(request, timeout=TIMEOUT) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("oversize")
        data = json.loads(raw)
        if provider == "openai":
            answer = data["choices"][0]["message"]["content"]
        elif provider == "anthropic":
            answer = "\n".join(block["text"] for block in data["content"] if block.get("type") == "text")
        else:
            answer = "\n".join(part["text"] for part in data["candidates"][0]["content"]["parts"] if "text" in part)
        if not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_PROMPT:
            raise ValueError("invalid answer")
        return answer
    except (OSError, URLError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise TutorError("Tutor provider request failed.") from None
