"""Model backends for the mini coding agent.

The agent builds its whole prompt as one string and only needs a client with
`complete(prompt, max_new_tokens) -> str`. This module adds, beside the local
Ollama backend, an OpenAI-compatible client that talks to any service exposing
`/v1/chat/completions` with the user's own API key (OpenRouter, DeepSeek,
OpenAI, Groq, Together, Mistral, a local vLLM/LM Studio, ...), plus a fallback
ladder so a cloud model can fall back to a local one when a key is missing or
the network is down.

Standard library only, to keep the project dependency-free.
"""

import json
import os
import urllib.error
import urllib.request

# Known OpenAI-compatible services: base URL, env var holding the key, and a
# sensible default model. "custom" lets the user point anywhere with --base-url.
# These are official endpoints; the user supplies their own key for each.
PROVIDERS = {
    "ollama": {
        "kind": "ollama",
        "base_url": "http://127.0.0.1:11434",
        "default_model": "qwen4:35b-a3b",
        "needs_key": False,
    },
    "openrouter": {
        "kind": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "env": "OPENROUTER_API_KEY",
        "default_model": "deepseek/deepseek-chat",
        "needs_key": True,
    },
    "deepseek": {
        "kind": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "env": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-chat",
        "needs_key": True,
    },
    "openai": {
        "kind": "openai",
        "base_url": "https://api.openai.com/v1",
        "env": "OPENAI_API_KEY",
        "default_model": "gpt-4o-mini",
        "needs_key": True,
    },
    "groq": {
        "kind": "openai",
        "base_url": "https://api.groq.com/openai/v1",
        "env": "GROQ_API_KEY",
        "default_model": "llama-3.3-70b-versatile",
        "needs_key": True,
    },
    "together": {
        "kind": "openai",
        "base_url": "https://api.together.xyz/v1",
        "env": "TOGETHER_API_KEY",
        "default_model": "deepseek-ai/DeepSeek-V3",
        "needs_key": True,
    },
    "mistral": {
        "kind": "openai",
        "base_url": "https://api.mistral.ai/v1",
        "env": "MISTRAL_API_KEY",
        "default_model": "mistral-small-latest",
        "needs_key": True,
    },
    "custom": {
        "kind": "openai",
        "base_url": "http://127.0.0.1:8000/v1",
        "env": "MINI_AGENT_API_KEY",
        "default_model": "local-model",
        "needs_key": False,
    },
}


def provider_names():
    return list(PROVIDERS.keys())


def resolve_key(provider, explicit=None):
    """API key for a provider: the explicit value wins, then its env var."""
    if explicit:
        return explicit.strip()
    env = PROVIDERS.get(provider, {}).get("env")
    return (os.environ.get(env, "").strip() if env else "") or None


def post_json(url, payload, headers, timeout):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


class OpenAICompatibleClient:
    """Chat-completions client for any OpenAI-compatible endpoint.

    The agent hands us one prompt string; we send it as a single user message,
    which keeps the agent's cache-friendly prompt shaping intact.
    """

    def __init__(self, model, base_url, api_key=None, temperature=0.2, top_p=0.9,
                 timeout=300, provider="openai", extra_headers=None):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.temperature = temperature
        self.top_p = top_p
        self.timeout = timeout
        self.provider = provider
        self.extra_headers = dict(extra_headers or {})

    def headers(self):
        headers = dict(self.extra_headers)
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.provider == "openrouter":
            # OpenRouter asks callers to identify the app; no user data here.
            headers.setdefault("HTTP-Referer", "https://github.com/rasbt/mini-coding-agent")
            headers.setdefault("X-Title", "mini-coding-agent")
        return headers

    def complete(self, prompt, max_new_tokens):
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature,
            "top_p": self.top_p,
            "max_tokens": max_new_tokens,
            "stream": False,
        }
        try:
            data = post_json(self.base_url + "/chat/completions", payload, self.headers(), self.timeout)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            hint = ""
            if exc.code in (401, 403):
                env = PROVIDERS.get(self.provider, {}).get("env", "the API key env var")
                hint = f"\nCheck your {self.provider} API key ({env})."
            raise RuntimeError(f"{self.provider} request failed with HTTP {exc.code}: {clip_body(body)}{hint}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Could not reach {self.provider} at {self.base_url}.\n"
                f"Check your network connection and --base-url.\nDetails: {exc}"
            ) from exc

        if isinstance(data, dict) and data.get("error"):
            error = data["error"]
            message = error.get("message") if isinstance(error, dict) else error
            raise RuntimeError(f"{self.provider} error: {message}")
        return extract_message(data)


def extract_message(data):
    """Pull the assistant text out of a chat-completions response."""
    try:
        choice = data["choices"][0]
    except (KeyError, IndexError, TypeError):
        return ""
    message = choice.get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        # Some providers return content as a list of parts.
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content or choice.get("text", "") or ""


def clip_body(text, limit=500):
    text = str(text)
    return text if len(text) <= limit else text[:limit] + "..."


class FallbackModelClient:
    """Try each client in order; on failure, fall to the next.

    `on_fallback(index, client, error)` is called when a client fails and
    another remains, so the front-end can tell the user a backup is taking over.
    """

    def __init__(self, clients, on_fallback=None):
        self.clients = [client for client in clients if client is not None]
        if not self.clients:
            raise ValueError("FallbackModelClient needs at least one client")
        self.on_fallback = on_fallback
        self.active = 0

    def complete(self, prompt, max_new_tokens):
        errors = []
        for index in range(self.active, len(self.clients)):
            client = self.clients[index]
            try:
                result = client.complete(prompt, max_new_tokens)
                self.active = index  # stick with the one that worked
                return result
            except Exception as exc:
                errors.append(f"{describe(client)}: {exc}")
                if index + 1 < len(self.clients) and self.on_fallback:
                    self.on_fallback(index, self.clients[index + 1], exc)
        raise RuntimeError("All model backends failed:\n- " + "\n- ".join(errors))


def describe(client):
    provider = getattr(client, "provider", None) or getattr(client, "__class__").__name__
    return f"{provider}:{getattr(client, 'model', '?')}"
