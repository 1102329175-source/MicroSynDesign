"""Run the demo through the same local HTTP proxy used by the browser."""

import argparse
import json

import httpx

EXPECTED = ["master", "literature", "strain", "interaction", "prediction", "optimization", "review"]


def run_demo(base_url: str):
    with httpx.Client(base_url=base_url, timeout=25) as client:
        home = client.get("/")
        home.raise_for_status()
        assert "MicroSynDesign" in home.text
        session = client.post("/api/sessions").raise_for_status().json()["session_id"]

        def submit(text):
            task = client.post(
                f"/api/sessions/{session}/tasks", json={"user_requirement": text},
            ).raise_for_status().json()["task_id"]
            completed = []
            kind = ""
            terminal = None
            with client.stream("GET", f"/api/tasks/{task}/events") as response:
                response.raise_for_status()
                assert response.headers["content-type"].startswith("text/event-stream")
                for line in response.iter_lines():
                    if line.startswith("event: "):
                        kind = line[7:]
                    if line.startswith("data: "):
                        data = json.loads(line[6:])
                        if kind == "step" and data["status"] == "completed":
                            completed.append(data["agent"])
                        elif kind == "terminal":
                            terminal = data
            assert terminal and terminal["status"] == "completed", terminal
            assert completed[0] == EXPECTED[0] and set(completed[1:3]) == set(EXPECTED[1:3]), completed
            assert completed[3:] == EXPECTED[3:], completed
            return client.get(f"/api/tasks/{task}").raise_for_status().json()

        initial = submit("设计一个土壤养分转化的模拟群落，包含三个成员，希望兼顾功能互补和稳定性。")
        plans = initial["intermediate_results"]["plans"]
        assert len(plans) == 3 and plans[0]["interaction_network"]
        explained = submit("为什么选这几个成员？")
        assert "所选方案" in explained["reply"]
        alternate = submit("推荐另一个组合")
        alternate_plan = alternate["intermediate_results"]["plans"][0]
        assert alternate_plan["community_id"] != plans[0]["community_id"]
        removed_member = alternate_plan["members"][0]["strain_id"]
        removed = submit(f"去掉{removed_member}会怎样？")
        assert "重新归一化" in removed["reply"]
        assert removed_member in removed["intermediate_results"]["intent"]["excluded"]
        history = client.get(f"/api/sessions/{session}").raise_for_status().json()
        assert len(history["tasks"]) == 4
        endpoint = f"/api/tasks/{initial['task_id']}/report"
        download = client.get(endpoint).raise_for_status()
        assert "attachment" in download.headers["content-disposition"]
        assert "Simulation" in download.text and "## 证据审核" in download.text
        print("Agents:", " -> ".join(EXPECTED))
        print("Evaluated:", initial["intermediate_results"]["evaluations"])
        print("Plans:", len(plans), "| history:", len(history["tasks"]), "| report bytes:", len(download.content))
        print("Report:", base_url.rstrip("/") + endpoint)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3020")
    args = parser.parse_args()
    run_demo(args.base_url)
