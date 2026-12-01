import json
import threading

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.schemas import Intent
from backend.tools.computation import analyze_metabolic_interaction, optimize_community, predict_community_function
from backend.tools.knowledge import catalog, query_strain


def test_simulated_edge_direction_and_evidence():
    edges = analyze_metabolic_interaction(list(catalog()[:4]))
    assert any((e.source_strain, e.target_strain, e.metabolite) == ("SIM-001", "SIM-002", "B") for e in edges)
    assert any(e.interaction_type == "competition" for e in edges)
    assert all(e.evidence_level == "simulation" and e.confidence is None for e in edges)


def test_optimizer_rankings_and_constraints():
    intent = Intent(scenario="soil", excluded=["SIM-003"])
    strains = query_strain(intent)
    edges = analyze_metabolic_interaction(strains)
    plans, evaluated = optimize_community(strains, edges, intent, set())
    assert evaluated > 0
    assert len({p.community_id for p in plans}) == 3
    assert [p.predicted_function.overall for p in plans] == sorted(
        (p.predicted_function.overall for p in plans), reverse=True
    )
    for plan in plans:
        assert sum(m.weight for m in plan.members) == pytest.approx(1)
        assert "SIM-003" not in {m.strain_id for m in plan.members}
    with pytest.raises(ValueError):
        predict_community_function(strains[:2], (0.7, 0.7), edges, intent)
    assert optimize_community(strains[:1], [], intent, set()) == ([], 0)


def send(client, session, text, focus=None, source=None, expected="completed"):
    submitted = client.post(f"/api/sessions/{session}/tasks", json={
        "user_requirement": text, "focus_community_id": focus, "source_task_id": source,
    })
    assert submitted.status_code == 202
    task_id = submitted.json()["task_id"]
    stream = client.get(f"/api/tasks/{task_id}/events")
    assert "event: terminal" in stream.text
    task = client.get(f"/api/tasks/{task_id}").json()
    assert task["task_status"] == expected, task
    return task, stream.text


def test_full_flow_and_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("MICRO_LITERATURE_ONLINE", "false")
    settings = Settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/health").json()["simulation"]
        session = client.post("/api/sessions").json()["session_id"]
        task, stream = send(client, session, "土壤养分转化，三个成员且稳定")
        completed = [s["agent"] for s in task["agent_steps"] if s["status"] == "completed"]
        assert completed[0] == "master" and set(completed[1:3]) == {"literature", "strain"}
        assert completed[3:] == ["interaction", "prediction", "optimization", "review"]
        assert "event: delta" in stream
        initial = task["intermediate_results"]["plans"][0]
        task_id = task["task_id"]
        report = client.get(f"/api/tasks/{task_id}/report")
        assert "attachment" in report.headers["content-disposition"]
        assert "Simulation" in report.text and "## 不确定性" in report.text
        assert (tmp_path / "reports" / f"{task_id}.md").read_text(encoding="utf-8") == report.text
        assert (tmp_path / "checkpoints.sqlite3").stat().st_size > 0
        last_id = [line[4:] for line in stream.splitlines() if line.startswith("id: ")][-1]
        assert "event:" not in client.get(f"/api/tasks/{task_id}/events?after={last_id}").text
        ids = [line[4:] for line in stream.splitlines() if line.startswith("id: ")]
        resumed = client.get(f"/api/tasks/{task_id}/events", headers={"Last-Event-ID": ids[len(ids)//2]})
        assert [line[4:] for line in resumed.text.splitlines() if line.startswith("id: ")] == ids[len(ids)//2+1:]

        explained, _ = send(client, session, "为什么选这几个成员？", initial["community_id"])
        assert all(member["name"] in explained["reply"] for member in initial["members"])
        assert explained["intermediate_results"]["plans"] == [initial]
        assert explained["intermediate_results"]["evaluations"] == 0
        alternate, _ = send(client, session, "推荐另一个组合")
        alternate_plan = alternate["intermediate_results"]["plans"][0]
        assert alternate_plan["community_id"] != initial["community_id"]
        assert alternate["intermediate_results"]["execution_plan"]["evidence"] == "reuse"
        assert all(step["agent"] != "literature" for step in alternate["agent_steps"])
        member = alternate_plan["members"][0]["strain_id"]
        removed, _ = send(client, session, f"去掉{member}会怎样？")
        assert "重新归一化" in removed["reply"]
        assert member in removed["intermediate_results"]["intent"]["excluded"]
        result = removed["intermediate_results"]
        delta = result["removal_comparison"]
        assert result["evaluations"] == 0 and len(result["plans"]) == 1
        assert {m["strain_id"] for m in delta["before"]["members"]} - {member} == {
            m["strain_id"] for m in delta["after"]["members"]
        }
        assert sum(m["weight"] for m in delta["after"]["members"]) == pytest.approx(1)
        assert set(result["sensitivity"]) == {"balanced", "function_first", "stability_first"}
        assert all(
            member not in {m["strain_id"] for m in plan["members"]}
            for plan in removed["intermediate_results"]["plans"]
        )
        historic, _ = send(client, session, "为什么选这几个成员？", initial["community_id"], task_id)
        assert historic["intermediate_results"]["intent"]["excluded"] == []
        assert historic["source_task_id"] == task_id and task_id in historic["final_report"]
        assert client.post(f"/api/sessions/{session}/tasks", json={
            "user_requirement": "解释", "source_task_id": task_id, "focus_community_id": "missing",
        }).status_code == 422
        another = client.post("/api/sessions").json()["session_id"]
        assert client.post(f"/api/sessions/{another}/tasks", json={
            "user_requirement": "解释", "source_task_id": task_id,
        }).status_code == 409
    with TestClient(create_app(settings)) as restarted:
        assert len(restarted.get(f"/api/sessions/{session}").json()["tasks"]) == 5
        assert len(restarted.get("/api/reports").json()) == 5


def test_cancellation_and_validation(tmp_path, monkeypatch):
    import asyncio
    from backend.tools import registry

    started = threading.Event()

    async def slow_literature(_online, _keywords):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(registry, "search_literature", slow_literature)
    with TestClient(create_app(Settings(tmp_path))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        path = f"/api/sessions/{session}/tasks"
        assert client.post(path, json={"user_requirement": "   "}).status_code == 422
        task = client.post(path, json={"user_requirement": "通用互补"}).json()
        assert started.wait(5)
        assert client.post(path, json={"user_requirement": "通用互补"}).status_code == 409
        task_id = task["task_id"]
        assert client.post(f"/api/tasks/{task_id}/cancel").json()["task_status"] == "cancelled"
        stream = client.get(f"/api/tasks/{task_id}/events").text
        terminal = json.loads(stream.split("event: terminal\ndata: ")[-1])
        assert terminal["status"] == "cancelled"
        assert client.get(f"/api/tasks/{task_id}/report").status_code == 404


def test_clarification_stops_and_resumes_after_restart(tmp_path):
    settings = Settings(tmp_path)
    with TestClient(create_app(settings)) as client:
        session = client.post("/api/sessions").json()["session_id"]
        incomplete, sse = send(client, session, "希望四个成员，稳定性优先", expected="clarification")
        assert incomplete["intermediate_results"]["design_request"]["member_count"] == 4
        assert "event: clarification_required" in sse and "event: tool_started" not in sse
        assert not incomplete["final_report"] and "水环境循环" in incomplete["reply"]
    with TestClient(create_app(settings)) as client:
        initial, _ = send(client, session, "水环境")
        assert initial["intermediate_results"]["intent"]["member_count"] == 4
        plan = initial["intermediate_results"]["plans"][0]
        missing, sse = send(client, session, "移除一个成员会怎样？", expected="clarification")
        assert "哪一个成员" in missing["reply"] and "（SIM-" in missing["reply"]
        assert [step["agent"] for step in missing["agent_steps"]] == ["master", "master"]
        assert plan["members"][-1]["strain_id"] not in missing["intermediate_results"]["design_request"]["excluded_strains"]
        assert not missing["tool_events"] and "event: clarification_required" in sse
        target = plan["members"][0]["strain_id"]
        retained, _ = send(client, session, f"保留 {target}", source=missing["task_id"], expected="clarification")
        assert retained["intermediate_results"]["design_request"]["excluded_strains"] == []
        resolved, _ = send(client, session, f"就是 {target}", source=missing["task_id"])
        assert resolved["intermediate_results"]["intent"]["excluded"] == [target]
        assert resolved["source_task_id"] == initial["task_id"]
        assert "重新归一化" in resolved["reply"]

        first, second = (member["strain_id"] for member in plan["members"][:2])
        choice, _ = send(client, session, f"移除{first}还是{second}？", source=initial["task_id"],
                         expected="clarification")
        assert not choice["intermediate_results"]["design_request"]["excluded_strains"]
        negated, _ = send(client, session, f"不要移除{first}", source=initial["task_id"], expected="clarification")
        assert not negated["intermediate_results"]["design_request"]["excluded_strains"]


def test_failing_tool_emits_terminal_and_agent_failure(tmp_path, monkeypatch):
    from dataclasses import replace
    from backend.tools.registry import TOOLS

    def fail(_state, _args):
        raise RuntimeError("test execution failure")

    monkeypatch.setitem(TOOLS, "extract_strain_features", replace(TOOLS["extract_strain_features"], function=fail))
    with TestClient(create_app(Settings(tmp_path))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        task, sse = send(client, session, "土壤，三个成员", expected="failed")
        assert "event: tool_failed" in sse and "event: agent_failed" in sse
        assert "test execution failure" not in sse
        assert task["agent_steps"][-1]["status"] == "failed"


def test_knowledge_stays_out_of_report_index_and_does_not_steal_design_context(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        designed, _ = send(client, session, "土壤养分转化，三个成员")
        task, _ = send(client, session, "FBA 是什么？")
        assert "化学计量" in task["reply"]
        assert task["intermediate_results"]["execution_plan"] == {
            "route": "knowledge", "agents": ["review"], "evidence": "none",
        }
        assert not task["final_report"] and "plans" not in task["intermediate_results"]
        assert client.get(f"/api/tasks/{task['task_id']}/report").status_code == 404

        cited, _ = send(client, session, "文献有哪些？")
        assert "参考资料" in cited["reply"]
        assert cited["intermediate_results"]["execution_plan"]["agents"] == ["literature", "review"]
        assert [item["task_id"] for item in client.get("/api/reports").json()] == [designed["task_id"]]
        clarified, _ = send(client, session, "移除一个成员", expected="clarification")
        assert clarified["source_task_id"] == designed["task_id"]
        assert "SIM-" in clarified["reply"]


def test_review_rejects_tampered_scores_without_export(tmp_path, monkeypatch):
    from dataclasses import replace
    from backend.tools.registry import TOOLS

    original = TOOLS["optimize_community"]

    def tamper(state, args):
        result = original.function(state, args)
        result.plans[0].predicted_function.overall = 42
        return result

    monkeypatch.setitem(TOOLS, "optimize_community", replace(original, function=tamper))
    with TestClient(create_app(Settings(tmp_path))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        task, stream = send(client, session, "土壤，三个成员", expected="failed")
        assert not task["final_report"] and "event: message_delta" not in stream
        assert task["agent_steps"][-1]["agent"] == "review"
        assert "event: agent_failed" in stream
        assert not list((tmp_path / "reports").glob("*.md"))


def test_sim_antagonism_requires_an_explicit_fixture_marker():
    first, second = catalog()[:2]
    annotated = first.model_copy(update={"inhibits": [second.strain_id]})
    edges = analyze_metabolic_interaction([annotated, second])
    observed = [edge for edge in edges if edge.interaction_type == "antagonism"]
    assert len(observed) == 1
    assert observed[0].source_strain == first.strain_id
    assert observed[0].evidence_level == "simulation" and observed[0].relation_basis == "simulation_rule"
    assert all(edge.interaction_type != "antagonism" for edge in analyze_metabolic_interaction([first, second]))


def test_new_design_honors_explicit_exclusion_without_removal_workflow(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        task, _ = send(client, session, "设计土壤模拟群落，三个成员，排除 SIM-001")
        result = task["intermediate_results"]
        assert result["execution_plan"]["route"] == "design"
        assert result["intent"]["excluded"] == ["SIM-001"]
        assert result["plans"] and all(
            all(member["strain_id"] != "SIM-001" for member in plan["members"]) for plan in result["plans"]
        )
