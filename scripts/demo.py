"""Exercise the local workflow over the same HTTP proxy and SSE used by the browser."""

import argparse
import json

import httpx

DESIGN_NODES = ["master", "literature", "strain", "interaction", "prediction", "optimization", "review"]


def submit(client, session: str, requirement: str, status: str = "completed", **context):
    task = client.post(
        f"/api/sessions/{session}/tasks", json={"user_requirement": requirement, **context},
    ).raise_for_status().json()
    path = f"/api/tasks/{task['task_id']}"
    events = []
    kind = ""
    with client.stream("GET", path + "/events") as response:
        response.raise_for_status()
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("event: "):
                kind = line[7:]
            elif line.startswith("data: "):
                events.append((kind, json.loads(line[6:])))
    assert events[-1][0] == "terminal" and events[-1][1]["status"] == status, events[-1]
    result = client.get(path).raise_for_status().json()
    assert result["task_status"] == status, result
    return result, events


def run_demo(base_url: str, live: bool = False):
    with httpx.Client(base_url=base_url, timeout=25) as client:
        assert "MicroSynDesign" in client.get("/").raise_for_status().text
        health = client.get("/api/health").raise_for_status().json()
        if live:
            assert (health["mode"], health["provider"], health["model"]) == ("model", "deepseek", "deepseek-flash")
        else:
            assert health["mode"] == "demo", "Start the service with LLM_PROVIDER=demo, or pass --live."
        project = client.post("/api/projects", json={"name": "科研工作台 HTTP 验收"}).raise_for_status().json()
        session = client.post("/api/sessions", json={"project_id": project["project_id"]}).raise_for_status().json()["session_id"]
        note = client.post(f"/api/sessions/{session}/messages", json={"content": "核对运行记录与报告。"}).raise_for_status().json()
        assert note["task_id"] is None

        design, events = submit(client, session, "为竞赛演示设计一个土壤养分转化的 SIM 模拟群落，包含三个成员，优先关注稳定性。")
        result = design["intermediate_results"]
        completed = [event["agent_name"] for kind, event in events if kind == "agent_completed"]
        assert completed[0] == DESIGN_NODES[0] and set(completed[1:3]) == set(DESIGN_NODES[1:3]), completed
        assert completed[3:] == DESIGN_NODES[3:], completed
        first = result["plans"][0]
        assert len(result["plans"]) == 3 and first["interaction_network"] and first["score_inputs"]
        if live:
            assert result["decision_source"] == "model" and not design["model_fallbacks"], design["model_fallbacks"]
            responding = {event["agent_name"] for kind, event in events
                          if kind == "agent_progress" and event["detail"] == "已接收到模型响应"}
            assert responding == {"master", "literature", "strain", "interaction", "review"}, responding

        source = {"source_task_id": design["task_id"], "focus_community_id": first["community_id"]}
        explained, _ = submit(client, session, "为什么选择这个已有方案里的成员？", **source)
        assert explained["intermediate_results"]["execution_plan"]["route"] == "explain"
        assert explained["intermediate_results"]["plans"] == [first]

        clarify, _ = submit(client, session, "移除一个成员会怎样？", "clarification", **source)
        assert "SIM-" in clarify["reply"] and not clarify["final_report"]
        member = first["members"][0]["strain_id"]
        removed, _ = submit(client, session, f"我指定移除 {member}。", source_task_id=clarify["task_id"])
        removal = removed["intermediate_results"]["removal_comparison"]
        assert removal["removed"] == member and removed["intermediate_results"]["evaluations"] == 0
        assert len(removal["after"]["members"]) == len(first["members"]) - 1
        if live:
            assert all(task["intermediate_results"]["decision_source"] == "model"
                       for task in (explained, clarify, removed))
        else:
            alternate, _ = submit(client, session, "推荐另一个组合", **source)
            assert all(plan["community_id"] != first["community_id"]
                       for plan in alternate["intermediate_results"]["plans"])
            answer, _ = submit(client, session, "FBA 是什么？")
            assert answer["intermediate_results"]["execution_plan"]["route"] == "knowledge"
            assert "化学计量" in answer["reply"] and not answer["final_report"]

        history = client.get(f"/api/sessions/{session}").raise_for_status().json()
        assert len(history["tasks"]) == (4 if live else 6)
        assert len(history["messages"]) == 1 + 2 * len(history["tasks"])
        runtime = client.get(f"/api/tasks/{design['task_id']}/runtime").raise_for_status().json()
        assert all(r["status"] == "completed" for r in runtime["runs"])
        assert {r["run_id"] for r in runtime["runs"]} == {a["run_id"] for a in runtime["artifacts"]}
        assert runtime["messages"][-1]["content"] == design["reply"]
        endpoint = f"/api/tasks/{design['task_id']}/report"
        report = client.get(endpoint).raise_for_status()
        assert "attachment" in report.headers["content-disposition"]
        assert "Simulation" in report.text and "## 证据审核" in report.text and "## 偏好敏感性" in report.text
        print("Agents:", " -> ".join(completed))
        print("Evaluated:", result["evaluations"], "| plans:", len(result["plans"]), "| history:", len(history["tasks"]))
        print("Evidence:", result["literature"]["retrieval"], result["literature"]["retrieval_issue"])
        print("Messages:", len(history["messages"]), "| runs:", len(runtime["runs"]), "| artifacts:", len(runtime["artifacts"]))
        print("Report:", base_url.rstrip("/") + endpoint)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3020")
    parser.add_argument("--live", action="store_true", help="Use DeepSeek for the minimal end-to-end scenario")
    args = parser.parse_args()
    run_demo(args.base_url, args.live)
