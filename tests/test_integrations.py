import asyncio

import httpx

from backend.config import Settings
from backend.tools.intent import interpret
from backend.tools.knowledge import bibliography, search_literature


def stub_client(monkeypatch, handler):
    client = httpx.AsyncClient

    def build(**options):
        return client(transport=httpx.MockTransport(handler), **options)

    monkeypatch.setattr(httpx, "AsyncClient", build)


def test_europe_pmc_metadata_and_offline_fallback(monkeypatch):
    original = bibliography()
    available = True

    def retrieve(request):
        assert request.url.host == "www.ebi.ac.uk"
        assert all(paper.doi in request.url.params["query"] for paper in original)
        if not available:
            raise httpx.ReadTimeout("demo timeout", request=request)
        results = [{"doi": p.doi, "title": p.title, "pubYear": p.year} for p in original]
        return httpx.Response(200, json={"resultList": {"result": results}})

    stub_client(monkeypatch, retrieve)
    online = asyncio.run(search_literature(True))
    assert online.retrieval == "online"
    assert all(p.source == "Europe PMC 元数据" for p in online.papers)
    available = False
    fallback = asyncio.run(search_literature(True))
    assert fallback.retrieval == "fallback" and fallback.papers == list(original)


def test_model_routes_only_supported_simulation_scenarios(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://model.example/v1")
    selected = "water"

    def retrieve(request):
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"scenario":"' + selected + '"}'}}]})

    stub_client(monkeypatch, retrieve)
    settings = Settings(tmp_path)
    intent = asyncio.run(interpret("自定义演示描述", settings, None, None))
    assert (intent.scenario, intent.selected_by) == ("water", "model")
    selected = "outside-demo"
    fallback = asyncio.run(interpret("自定义演示描述", settings, None, None))
    assert (fallback.scenario, fallback.selected_by) == ("general", "fallback")
