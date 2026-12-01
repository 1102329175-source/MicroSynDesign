import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.llm.client import LLMClient
from backend.main import create_app
from backend.schemas import DesignRequest
from backend.tools.knowledge import bibliography, search_literature
from test_workflow import send


def stub_client(monkeypatch, handler):
    client = httpx.AsyncClient

    def build(**options):
        return client(transport=httpx.MockTransport(handler), **options)

    monkeypatch.setattr(httpx, "AsyncClient", build)


def model_environment(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("LLM_API_KEY", "test-key")


def paper_payload():
    return {"resultList": {"result": [
        {"title": "Microbial communities in soil ecology", "doi": "10.0000/example", "pubYear": "2025",
         "abstractText": "<p>We measured variation in soil ecological samples.</p>"},
        {"title": "Review of microbial community dynamics", "pubYear": "2024", "id": "100",
         "source": "MED", "pubTypeList": {"pubType": ["Review"]}, "abstractText": "This review studies community dynamics."},
    ]}}


def test_europe_pmc_topic_metadata_classification_and_offline_fallback(monkeypatch):
    available = True

    def retrieve(request):
        assert request.url.host == "www.ebi.ac.uk"
        assert "soil ecology" in request.url.params["query"]
        assert "DOI:" not in request.url.params["query"]
        assert request.url.params["resultType"] == "core"
        if not available:
            raise httpx.ReadTimeout("demo timeout", request=request)
        return httpx.Response(200, json=paper_payload())

    stub_client(monkeypatch, retrieve)
    online = asyncio.run(search_literature(True, ["soil ecology"]))
    assert online.retrieval == "online"
    assert online.papers[0].abstract.startswith("We measured")
    assert online.papers[0].study_object == "土壤生态样本"
    assert online.papers[0].study_type == "experimental_abstract"
    assert online.papers[0].study_type_basis == "heuristic"
    assert online.papers[0].original_url == online.papers[0].url
    assert online.papers[0].evidence_level == "literature_background"
    assert online.papers[1].study_type == "method_background"
    assert online.papers[1].study_type_basis == "metadata"
    assert online.papers[1].url.endswith("/article/MED/100")
    available = False
    fallback = asyncio.run(search_literature(True, ["soil ecology"]))
    assert fallback.retrieval == "fallback" and fallback.papers == list(bibliography())
    assert fallback.keywords == ["soil ecology"]
    assert fallback.retrieval_issue == "timeout"


def test_legacy_configuration_and_explicit_demo(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-legacy")
    monkeypatch.setenv("OPENAI_MODEL", "fixture-model")
    legacy = Settings(tmp_path)
    assert (legacy.mode, legacy.provider, legacy.model) == ("model", "openai-compatible", "fixture-model")
    monkeypatch.setenv("LLM_PROVIDER", "demo")
    assert Settings(tmp_path).mode == "demo"


def completion(payload):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(payload)}}]})


def stream_call(name, arguments, extra_arguments=None):
    def event(delta, finish=None):
        return "data: " + json.dumps({"choices": [{"delta": delta, "finish_reason": finish}]}) + "\n\n"

    midpoint = len(arguments) // 2
    extra = event({"tool_calls": [{"index": 1, "id": "call-2", "type": "function",
                                  "function": {"name": name, "arguments": extra_arguments}}]}) if extra_arguments else ""
    stream = (
        ": keep-alive\n\n" +
        event({"tool_calls": [{"index": 0, "id": "call-1", "type": "function",
                               "function": {"name": name, "arguments": arguments[:midpoint]}}]}) +
        event({"tool_calls": [{"index": 0, "function": {"arguments": arguments[midpoint:]}}]}) +
        extra + event({}, "tool_calls") + "data: [DONE]\n\n"
    )
    return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=stream)


def request_data(**changes):
    return {
        "action": "design", "scenario": "soil", "target_function": "资源回收",
        "application_context": "试验田", "member_count": 3, "stability_preference": "stability_first",
        "constraints": ["三个成员"], "excluded_strains": [], "needs_clarification": False,
        "clarification_question": None,
        "agents": ["literature", "strain", "interaction", "prediction", "optimization", "review"],
        **changes,
    }


def sse_records(text):
    return [
        (lines[1][7:], json.loads(lines[2][6:]))
        for block in text.split("\n\n") if (lines := block.splitlines()) and lines[0].startswith("id: ")
    ]


def test_deepseek_parallel_tools_report_and_stream(monkeypatch, tmp_path):
    model_environment(monkeypatch)
    strain_started = asyncio.Event()
    literature_started = asyncio.Event()
    seen_tools = []
    calls = []
    lists = {
        "search_literature": {"paper_indices": [0, 40]},
        "query_strain": {"priority_ids": ["SIM-001", "SIM-999"]},
        "analyze_metabolic_interaction": {"focus": ["exchange", "antagonism"]},
    }

    async def retrieve(request):
        if request.url.host == "www.ebi.ac.uk":
            literature_started.set()
            await asyncio.wait_for(strain_started.wait(), timeout=2)
            assert "reproducibility" in request.url.params["query"]
            assert "ecological modeling" in request.url.params["query"]
            return httpx.Response(200, json=paper_payload())

        calls.append(request)
        assert request.url.host == "api.deepseek.com"
        assert request.url.path == "/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["stream"] and body["model"] == "deepseek-flash"
        assert body["thinking"] == {"type": "disabled"}
        tools = [item["function"]["name"] for item in body.get("tools", [])]
        assert body["messages"][0]["role"] == "system"
        if not tools:
            assert body["response_format"] == {"type": "json_object"}
            user_payload = json.loads(body["messages"][1]["content"])
            if "audit" in user_payload:
                assert user_payload["audit"]["checks"]
                return completion({"emphasis": ["weights", "simulation"]})
            if user_payload["user_requirement"].startswith("为什么"):
                assert user_payload["can_reuse_papers"] and user_payload["focus"]["members"]
                return completion(request_data(
                    action="explain", agents=["strain", "interaction", "prediction", "optimization", "review"],
                ))
            return completion(request_data(agents=["review"]))

        if isinstance(body.get("tool_choice"), dict):
            name = body["tool_choice"]["function"]["name"]
            assert name in tools
            if name == "query_strain":
                strain_started.set()
                await asyncio.wait_for(literature_started.wait(), timeout=2)
            if name == "search_literature":
                return stream_call(name, '{"keywords":["reproducibility"]}', '{"keywords":["ecological modeling"]}')
            return stream_call(name, "{}")

        assistant = next(message for message in reversed(body["messages"]) if message["role"] == "assistant")
        tool_results = [message for message in body["messages"] if message["role"] == "tool"]
        name = assistant["tool_calls"][0]["function"]["name"]
        assert [message["tool_call_id"] for message in tool_results] == (
            ["call-1", "call-2"] if name == "search_literature" else ["call-1"]
        )
        seen_tools.append(name)
        assert body["response_format"] == {"type": "json_object"}
        assert body["tool_choice"] == "none"
        return completion(lists[name])

    stub_client(monkeypatch, retrieve)
    with TestClient(create_app(Settings(tmp_path))) as client:
        assert client.get("/api/health").json()["model"] == "deepseek-flash"
        session = client.post("/api/sessions").json()["session_id"]
        task, stream = send(client, session, "试验田资源回收，三个成员")
        result = task["intermediate_results"]
        request = DesignRequest.model_validate(result["design_request"])
        assert request.target_function == "资源回收" and request.application_context == "试验田"
        assert result["intent"]["selected_by"] == "model" and result["intent"]["stability_weight"] == 0.70
        assert result["literature"]["retrieval"] == "online" and result["literature"]["highlighted"] == [0]
        assert len(result["candidates"]) == len(result["strains"])
        assert sum(candidate["prioritized"] for candidate in result["candidates"]) == 1
        assert "潜在拮抗" not in result["interaction_explanation"]
        assert result["scoring_version"] in task["final_report"]
        assert result["audit_emphasis"]
        assert len(calls) == 8 and set(seen_tools) == set(lists)

        records = sse_records(stream)
        groups = {}
        for name, entry in records:
            assert entry["task_id"] == task["task_id"] and entry["timestamp"] and entry["detail"]
            assert entry["agent_name"] and entry["status"]
            groups.setdefault(name, []).append(entry)
        assert {"step", "delta", "agent_progress", "agent_started", "agent_completed",
                "tool_started", "tool_completed", "message_delta", "terminal"} <= groups.keys()
        assert [r["tool"] for r in task["tool_events"] if r["event"] == "tool_completed"].count("review") == 1
        assert "".join(entry["text"] for entry in groups["message_delta"]) == task["reply"]
        assert next(i for i, (name, _) in enumerate(records) if name == "message_delta") < next(
            i for i, (name, entry) in enumerate(records) if name == "tool_completed" and entry["tool"] == "generate_design_report"
        )
        completed = [entry["agent_name"] for entry in groups["agent_completed"]]
        assert {"literature", "strain"} == set(completed[1:3]) and completed[3] == "interaction"
        follow_up, _ = send(client, session, "为什么选这些成员？")
        assert follow_up["intermediate_results"]["agent_plan"] == ["review"]
        assert [event["tool"] for event in follow_up["tool_events"] if event["event"] == "tool_completed"] == [
            "review", "generate_design_report",
        ]
        assert len(calls) == 9
        assert follow_up["intermediate_results"]["literature"] == result["literature"]


@pytest.mark.parametrize("failure", ["http", "schema", "json", "truncated", "filtered"])
def test_master_fallback_uses_local_tools_without_repeated_model_requests(monkeypatch, tmp_path, failure):
    model_environment(monkeypatch)
    monkeypatch.setenv("MICRO_LITERATURE_ONLINE", "false")
    count = 0

    def retrieve(request):
        nonlocal count
        count += 1
        if failure == "http":
            return httpx.Response(503)
        if failure == "json":
            return httpx.Response(200, content=b"invalid JSON")
        if failure == "truncated":
            return httpx.Response(200, headers={"Content-Type": "text/event-stream"},
                                  text='data: {"choices":[{"delta":{"content":"unfinished"}}]}\n\n')
        if failure == "filtered":
            return httpx.Response(200, json={"choices": [{"finish_reason": "content_filter"}]})
        return completion(request_data(scenario="undefined"))

    stub_client(monkeypatch, retrieve)
    with TestClient(create_app(Settings(tmp_path))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        task, stream = send(client, session, "通用互补，三个成员")
        assert task["intermediate_results"]["intent"]["selected_by"] == "fallback"
        assert count == 1 and "event: model_fallback" in stream
        assert task["model_fallbacks"][0]["agent_name"] == "master"
        assert task["intermediate_results"]["plans"]


def test_ambiguous_removal_requires_explicit_id_even_if_model_invents_it(monkeypatch, tmp_path):
    model_environment(monkeypatch)
    monkeypatch.setenv("MICRO_LITERATURE_ONLINE", "false")
    requested = []

    def retrieve(request):
        body = json.loads(request.content)
        requested.append(body)
        return completion(request_data(
            action="remove", excluded_strains=["SIM-001"], needs_clarification=False,
            clarification_question=None, agents=[],
        ))

    stub_client(monkeypatch, retrieve)
    with TestClient(create_app(Settings(tmp_path))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        task, stream = send(client, session, "移除一个成员", expected="clarification")
        assert task["intermediate_results"]["design_request"]["excluded_strains"] == []
        assert len(requested) == 1 and "event: clarification_required" in stream
        assert "event: tool_started" not in stream


def test_llm_timeout_is_sanitized(monkeypatch, tmp_path):
    model_environment(monkeypatch)

    def retrieve(request):
        raise httpx.ReadTimeout("hidden transport detail", request=request)

    async def request():
        from backend.llm.client import ModelError

        async with httpx.AsyncClient(transport=httpx.MockTransport(retrieve)) as http:
            model = LLMClient(Settings(tmp_path), http)
            with pytest.raises(ModelError, match="模型请求超时"):
                await model.complete(
                    [], tools=[], choice=None, json_output=True,
                    agent="master", task_id="fixture", on_response=lambda: None,
                )

    asyncio.run(request())


@pytest.mark.parametrize("name,arguments", [
    ("unregistered", "{}"),
    ("search_literature", '{"keywords":["not-allowed"]}'),
    ("search_literature", "[]"),
])
def test_invalid_tool_calls_are_rejected_before_execution(name, arguments):
    from backend.agents.runner import AgentRun
    from backend.llm.client import Completion, FunctionCall

    class FakeModel:
        async def complete(self, *args, **kwargs):
            return Completion(calls=[FunctionCall(id="test", name=name, arguments=arguments)])

    events = []
    runner = AgentRun("literature", {"task_id": "fixture"}, events.append, FakeModel())
    assert asyncio.run(runner.annotate({}, "search_literature")) is None
    assert not runner.tool_results
    assert any(event["event"] == "model_fallback" for event in events)
    assert not any(event["event"] == "tool_started" for event in events)
