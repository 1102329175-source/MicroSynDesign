import json

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.replay import replay_task
from backend.schemas import DesignRequest, Task
from backend.store import Store
from backend.tools.intent import prepare_request
from backend.tools.member_count import requested_count
from test_integrations import completion, model_environment, request_data, stub_client
from test_workflow import send


FIVE = "设计一个土壤养分转化的模拟群落，包含五个成员，希望兼顾功能互补和稳定性。"


def test_five_members_from_user_sentence_and_resize(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        sid = client.post("/api/sessions").json()["session_id"]
        task, _ = send(client, sid, FIVE)
        result = task["intermediate_results"]
        assert result["design_request"]["stability_preference"] == "balanced"
        assert result["intent"]["member_count"] == 5
        assert result["evaluations"] == 126
        assert result["scoring_config"]["extended_grid"] == "equal-transfer-v1"
        assert len(result["plans"]) == 3 and result["audit"]["checks"]
        for plan in result["plans"]:
            assert len({m["strain_id"] for m in plan["members"]}) == 5
            assert sum(m["weight"] for m in plan["members"]) == pytest.approx(1)
        assert replay_task(Task.model_validate(task))["search"] == {"status": "verified", "evaluations": 126}
        larger, _ = send(client, sid, "再多一位", source=task["task_id"])
        assert len(larger["intermediate_results"]["plans"][0]["members"]) == 6
        assert larger["intermediate_results"]["evaluations"] == 31


def test_stock_after_exclusions_and_short_clarification(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        sid = client.post("/api/sessions").json()["session_id"]
        waiting, _ = send(client, sid, "设计土壤群落，六个成员，排除 SIM-001，稳定性优先", expected="clarification")
        assert "6 个成员" in waiting["reply"] and "5 个可用" in waiting["reply"]
        assert not waiting["tool_events"] and not waiting["final_report"]
        result, _ = send(client, sid, "五个就行")
        intent = result["intermediate_results"]["intent"]
        assert (intent["member_count"], intent["scenario"], intent["excluded"], intent["stability_weight"]) == (
            5, "soil", ["SIM-001"], 0.7,
        )
        assert len(result["intermediate_results"]["plans"]) == 1
        assert all(m["strain_id"] != "SIM-001" for m in result["intermediate_results"]["plans"][0]["members"])
        unavailable, _ = send(client, sid, "换一组成员", expected="clarification")
        assert "同人数只有这一组" in unavailable["reply"]
        changed, _ = send(client, sid, "改成四个吧")
        assert len(changed["intermediate_results"]["plans"][0]["members"]) == 4


def test_preserve_requested_count_when_switching_scene_and_follow_long_plan_id(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        sid = client.post("/api/sessions").json()["session_id"]
        waiting, _ = send(client, sid, "想做十个成员的土壤模拟群落", expected="clarification")
        assert "6 个可用" in waiting["reply"] and "通用场景" in waiting["reply"]
        result, _ = send(client, sid, "保持数量，换成通用场景")
        plan = result["intermediate_results"]["plans"][0]
        assert len(plan["members"]) == 10 and result["intermediate_results"]["evaluations"] == 91
        explained, _ = send(client, sid, "解释这个方案", focus=plan["community_id"])
        assert explained["intermediate_results"]["plans"] == [plan]


def test_old_clarification_recovers_five_from_original_request(tmp_path):
    db = Store(tmp_path)
    sid = db.create_session("default", "旧会话")["session_id"]
    old = db.start(sid, FIVE, "demo")
    old_question = "你希望方案包含两个、三个还是四个模拟成员？"
    db.finish(old.task_id, "clarification", reply=old_question, intermediate_results={
        "design_request": request_data(member_count=3, needs_clarification=True, clarification_question=old_question),
        "request_context": FIVE,
    })
    with TestClient(create_app(Settings(tmp_path))) as client:
        task, _ = send(client, sid, "按刚才的继续", source=old.task_id)
        assert len(task["intermediate_results"]["plans"][0]["members"]) == 5
        assert client.get(f"/api/tasks/{old.task_id}").json()["reply"] == old_question


def test_a_model_count_cannot_override_an_explicit_feasible_request():
    model = DesignRequest.model_validate(request_data(member_count=3, needs_clarification=True,
                                                      clarification_question="请确认成员数量。"))
    req, intent, plan, _ = prepare_request(model, FIVE, FIVE, None, None, None, "model", False)
    assert (req.member_count, intent.member_count, plan.route) == (5, 5, "design")


@pytest.mark.parametrize(("sentence", "base", "expected"), [
    ("我希望四个成员，不，改成五个吧", 3, 5), ("５ 个模拟成员", None, 5),
    ("七", 3, 7), ("再加两个成员", 3, 5), ("十二个成员", None, 12),
    ("零个成员", None, 0), ("换成五份报告", 3, None), ("看看 SIM-005 成员的情况", 3, None),
])
def test_count_expressions(sentence, base, expected):
    assert requested_count(sentence, context_size=base) == expected


def test_open_chat_uses_real_conversation_path_and_anchored_history(monkeypatch, tmp_path):
    model_environment(monkeypatch)
    payloads = []

    def respond(request):
        body = json.loads(request.content)
        assert "tools" not in body
        data = json.loads(body["messages"][1]["content"])
        payloads.append(data)
        answer = "我建议的名字是星图。" if not data["conversation"] else "沿用上一条讨论的名字：星图。"
        return completion(request_data(action="chat", chat_reply=answer, agents=["optimization"]))

    stub_client(monkeypatch, respond)
    with TestClient(create_app(Settings(tmp_path))) as client:
        sid = client.post("/api/sessions").json()["session_id"]
        assert client.post(f"/api/sessions/{sid}/messages", json={"content": "只存于本机的笔记"}).status_code == 201
        first, _ = send(client, sid, "给我的海报想个名字")
        second, stream = send(client, sid, "把刚才那个名字写进一句话")
        send(client, sid, "从第一条重新展开", source=first["task_id"])
        assert payloads[0]["conversation"] == []
        earlier = [{"role": "user", "content": "给我的海报想个名字"}, {"role": "assistant", "content": first["reply"]}]
        assert payloads[1]["conversation"] == payloads[2]["conversation"] == earlier
        assert second["intermediate_results"]["execution_plan"] == {"route": "chat", "agents": [], "evidence": "none"}
        assert second["intermediate_results"]["decision_source"] == "model" and "星图" in second["reply"]
        assert "event: message_delta" in stream and not second["tool_events"]
        assert not client.get("/api/reports").json()
        assert not client.get(f"/api/tasks/{second['task_id']}/runtime").json()["artifacts"]


def test_chat_during_pending_design_keeps_choice_across_restart(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        sid = client.post("/api/sessions").json()["session_id"]
        waiting, _ = send(client, sid, "设计土壤群落，七个成员", expected="clarification")
        discussed, _ = send(client, sid, "你好，帮我写首诗", source=waiting["task_id"])
        assert discussed["intermediate_results"]["execution_plan"]["route"] == "chat"
        assert "本地规则" in discussed["reply"]
    with TestClient(create_app(Settings(tmp_path))) as client:
        task, _ = send(client, sid, "那就五个", source=discussed["task_id"])
        assert task["intermediate_results"]["intent"]["scenario"] == "soil"
        assert len(task["intermediate_results"]["plans"][0]["members"]) == 5


def test_chat_remembers_the_selected_plan_and_allows_switching_out_of_removal(tmp_path):
    with TestClient(create_app(Settings(tmp_path))) as client:
        sid = client.post("/api/sessions").json()["session_id"]
        designed, _ = send(client, sid, FIVE)
        second = designed["intermediate_results"]["plans"][1]
        chat, _ = send(client, sid, "你好", source=designed["task_id"], focus=second["community_id"])
        explanation, _ = send(client, sid, "解释所选方案", source=chat["task_id"])
        assert explanation["intermediate_results"]["plans"] == [second]
        waiting, _ = send(client, sid, "移除一个成员", expected="clarification")
        resized, _ = send(client, sid, "改成六个", source=waiting["task_id"])
        assert resized["intermediate_results"]["execution_plan"]["route"] == "design"
        assert len(resized["intermediate_results"]["plans"][0]["members"]) == 6
