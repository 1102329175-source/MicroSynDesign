import asyncio
import json

import httpx
import pytest

from backend.config import Settings
from backend.llm.client import LLMClient


@pytest.mark.parametrize(("provider", "environment", "url", "token_field", "key", "options"), [
    ("deepseek", {"DEEPSEEK_API_KEY": "deepseek-key"}, "https://api.deepseek.com", "max_tokens", "deepseek-key",
     {"thinking": {"type": "disabled"}}),
    ("openai", {"OPENAI_MODEL": "test-openai", "OPENAI_API_KEY": "openai-key"}, "https://api.openai.com/v1",
     "max_completion_tokens", "openai-key", {}),
    ("qwen", {"QWEN_MODEL": "test-qwen", "QWEN_BASE_URL": "https://qwen.example/v1",
              "DASHSCOPE_API_KEY": "qwen-key", "QWEN_ENABLE_THINKING": "false"}, "https://qwen.example/v1",
     "max_tokens", "qwen-key", {"enable_thinking": False}),
    ("ollama", {"OLLAMA_MODEL": "test-local"}, "http://127.0.0.1:11434/v1", "max_tokens", None, {}),
    ("openai-compatible", {"LLM_MODEL": "test-gateway", "LLM_API_KEY": "gateway-key",
                           "LLM_BASE_URL": "https://gateway.example/v1"}, "https://gateway.example/v1",
     "max_tokens", "gateway-key", {}),
])
def test_provider_chat_and_tool_payload(monkeypatch, provider, environment, url, token_field, key, options):
    monkeypatch.setenv("LLM_PROVIDER", provider)
    for name, value in environment.items():
        monkeypatch.setenv(name, value)
    settings = Settings()
    assert settings.mode == "model"
    turns = []
    tools = [{"type": "function", "function": {"name": "lookup", "parameters": {"type": "object"}}}]

    def respond(request):
        payload = json.loads(request.content)
        assert str(request.url) == url + "/chat/completions"
        assert request.headers.get("Authorization") == (f"Bearer {key}" if key else None)
        assert payload["model"] == settings.model and payload["stream"] is True
        assert payload[token_field] == 2048
        assert {k: payload[k] for k in ("thinking", "enable_thinking") if k in payload} == options
        turns.append(payload)
        if len(turns) == 1:
            assert payload["tools"] == tools and payload["tool_choice"] == "auto"
            call = {"index": 0, "id": "call-1", "function": {"name": "lookup", "arguments": "{}"}}
            delta, reason = {"tool_calls": [call]}, "tool_calls"
        else:
            assert payload["response_format"] == {"type": "json_object"}
            assert "tools" not in payload
            delta, reason = {"content": '{"ok":true}'}, "stop"
        events = [{"delta": delta, "finish_reason": None}, {"delta": {}, "finish_reason": reason}]
        sse = "".join(f"data: {json.dumps({'choices': [event]})}\n\n" for event in events) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=sse)

    async def call():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            client = LLMClient(settings, http)
            context = {"agent": "master", "task_id": "test", "on_response": lambda: None}
            first = await client.complete([], tools=tools, choice="auto", json_output=False, **context)
            assert [(item.name, item.arguments) for item in first.calls] == [("lookup", "{}")]
            second = await client.complete([], tools=[], choice=None, json_output=True, **context)
            assert json.loads(second.content) == {"ok": True}

    asyncio.run(call())
    assert len(turns) == 2


def test_provider_selection_keeps_credentials_separate(monkeypatch):
    assert (Settings().provider, Settings().mode) == ("deepseek", "demo")
    monkeypatch.setenv("LLM_API_KEY", "existing-deepseek-key")
    assert Settings().mode == "model"
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_MODEL", "test-openai")
    assert Settings().mode == "demo" and not Settings().api_key
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    monkeypatch.delenv("LLM_API_KEY")
    monkeypatch.delenv("LLM_PROVIDER")
    assert Settings().provider == "openai-compatible" and Settings().mode == "model"
    monkeypatch.setenv("LLM_PROVIDER", "openai-compatible")
    monkeypatch.setenv("LLM_MODEL", "test-gateway")
    monkeypatch.setenv("LLM_BASE_URL", "https://gateway.example/v1")
    assert Settings().mode == "demo" and not Settings().api_key
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    assert Settings().mode == "demo" and not Settings().api_key


@pytest.mark.parametrize("url", ["http://external.example/v1", "https://u:p@example.com/v1",
                                "https://example.com/v1/chat/completions"])
def test_provider_rejects_invalid_base_urls(monkeypatch, url):
    monkeypatch.setenv("LLM_PROVIDER", "openai-compatible")
    monkeypatch.setenv("LLM_BASE_URL", url)
    with pytest.raises(ValueError, match="base URL"):
        Settings()
