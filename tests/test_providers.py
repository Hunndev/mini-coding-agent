
import pytest

import model_providers
from mini_coding_agent import build_arg_parser, build_model_client, build_one_client, model_for
from model_providers import (
    FallbackModelClient,
    OpenAICompatibleClient,
    extract_message,
    resolve_key,
)


def parse(argv):
    return build_arg_parser().parse_args(argv)


def test_extract_message_handles_string_and_list_content():
    assert extract_message({"choices": [{"message": {"content": "hi"}}]}) == "hi"
    listed = {"choices": [{"message": {"content": [{"text": "a"}, {"text": "b"}]}}]}
    assert extract_message(listed) == "ab"
    assert extract_message({"choices": []}) == ""


def test_openai_client_builds_payload_and_auth_header(monkeypatch):
    captured = {}

    def fake_post(url, payload, headers, timeout):
        captured["url"] = url
        captured["payload"] = payload
        captured["headers"] = headers
        return {"choices": [{"message": {"content": "result"}}]}

    monkeypatch.setattr(model_providers, "post_json", fake_post)
    client = OpenAICompatibleClient(
        model="deepseek/deepseek-chat",
        base_url="https://openrouter.ai/api/v1",
        api_key="sk-test",
        provider="openrouter",
    )
    out = client.complete("hello prompt", max_new_tokens=128)

    assert out == "result"
    assert captured["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert captured["payload"]["model"] == "deepseek/deepseek-chat"
    assert captured["payload"]["messages"] == [{"role": "user", "content": "hello prompt"}]
    assert captured["payload"]["max_tokens"] == 128
    assert captured["headers"]["Authorization"] == "Bearer sk-test"
    assert captured["headers"]["X-Title"] == "mini-coding-agent"


def test_resolve_key_prefers_explicit_then_env(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "from-env")
    assert resolve_key("deepseek", "explicit") == "explicit"
    assert resolve_key("deepseek") == "from-env"
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert resolve_key("deepseek") is None


class StubClient:
    def __init__(self, provider, model, answers):
        self.provider = provider
        self.model = model
        self.answers = list(answers)
        self.calls = 0

    def complete(self, prompt, max_new_tokens):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_fallback_uses_backup_then_sticks():
    events = []
    primary = StubClient("openrouter", "x", [RuntimeError("down"), "primary-2"])
    backup = StubClient("ollama", "qwen", ["backup-1", "backup-2"])
    ladder = FallbackModelClient([primary, backup], on_fallback=lambda i, c, e: events.append(c.provider))

    assert ladder.complete("p", 10) == "backup-1"
    assert events == ["ollama"]
    # It sticks with the backup that worked instead of retrying the primary.
    assert ladder.complete("p", 10) == "backup-2"
    assert primary.calls == 1


def test_fallback_raises_when_all_fail():
    a = StubClient("openrouter", "x", [RuntimeError("a-bad")])
    b = StubClient("ollama", "y", [RuntimeError("b-bad")])
    with pytest.raises(RuntimeError) as info:
        FallbackModelClient([a, b]).complete("p", 10)
    assert "a-bad" in str(info.value) and "b-bad" in str(info.value)


def test_cloud_provider_without_key_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    args = parse(["--provider", "deepseek"])
    with pytest.raises(RuntimeError) as info:
        build_one_client(args, "deepseek")
    assert "needs an API key" in str(info.value)


def test_model_for_uses_provider_default_when_unset():
    args = parse(["--provider", "deepseek"])
    assert model_for(args, "deepseek") == "deepseek-chat"
    args = parse(["--provider", "deepseek", "--model", "deepseek-reasoner"])
    assert model_for(args, "deepseek") == "deepseek-reasoner"


def test_build_one_client_targets_custom_base_url():
    args = parse(["--provider", "custom", "--base-url", "http://localhost:1234/v1", "--model", "local-x"])
    client = build_one_client(args, "custom")
    assert isinstance(client, OpenAICompatibleClient)
    assert client.base_url == "http://localhost:1234/v1"
    assert client.model == "local-x"


def test_build_model_client_skips_unbuildable_fallback(monkeypatch):
    # openai fallback has no key, so the ladder collapses to just the custom primary.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    args = parse(["--provider", "custom", "--fallback", "openai"])
    client = build_model_client(args)
    assert isinstance(client, OpenAICompatibleClient)
    assert client.provider == "custom"
