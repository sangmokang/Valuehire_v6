import asyncio

import httpx
import pytest

import adapters.ollama as adapter


def test_remote_redirect_is_rejected_without_any_external_request(monkeypatch):
    original_client = httpx.AsyncClient
    contacted = []

    def respond(request):
        contacted.append(str(request.url))
        return httpx.Response(307, headers={"location": "https://cloud.invalid/api/embed"})

    def local_transport(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return original_client(**kwargs, transport=httpx.MockTransport(respond))

    monkeypatch.setattr(adapter.httpx, "AsyncClient", local_transport)
    ollama = adapter.Ollama(
        "http://127.0.0.1:11435",
        "test",
        adapter.Model("qwen3:8b-q4_K_M", "a" * 64),
        adapter.Model("qwen3-embedding:0.6b", "b" * 64),
    )
    with pytest.raises(adapter.InferenceError, match="LOCAL_INFERENCE_FAILED"):
        asyncio.run(ollama.embed(["synthetic fixture"]))
    assert contacted == ["http://127.0.0.1:11435/api/version"]
