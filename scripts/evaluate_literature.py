"""Score one saved Literature task against the published Phase 6 fixture."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from backend.config import ROOT


BENCHMARK = ROOT / "evaluation/literature/community-methods.json"


def evaluate(runtime):
    fixture = json.loads(BENCHMARK.read_text(encoding="utf-8"))
    task = runtime["task"]
    result = task["intermediate_results"].get("research", {})
    audit = result.get("audit", {})
    records = [call for run in runtime["runs"] for call in run["tool_calls"]]
    tools = {call["tool_name"] for call in records if call["status"] == "completed"}
    sources = [{key: row[key] for key in ("dataset_id", "version")} for row in result.get("sources", [])]
    checks = {
        "document_identity": sorted(pmid for item in audit.get("citations", []) for pmid in item["pmids"]) == fixture["pmids"],
        "corpus_version": fixture["source"] in sources,
        "evidence_boundary": (audit.get("summary", {}).get("counts") == fixture["evidence_counts"]
                              and fixture["figure_locator"] in (task["final_report"] or "")),
        "tool_execution": set(fixture["tools"]) <= tools,
        "skill_execution": {item["name"]: item["version"] for item in result.get("skills", [])} == fixture["skills"],
        "outputs": {f["logical_path"] for f in result.get("files", [])} == set(fixture["artifacts"]),
        "reviewed_completion": task["task_status"] == "completed" and audit.get("status") == "accepted" and audit.get("revision") == 1,
    }
    return {
        "benchmark": fixture["benchmark_id"], "benchmark_version": fixture["version"], "task_id": task["task_id"],
        "input": task["user_requirement"], "task_kind": fixture["task_kind"], "prompt_version": fixture["version"],
        "model": None, "execution": "deterministic", "tool_contract": "research-v1", "retrieval": result.get("retrieval"),
        "sources": sources, "skills": result.get("skills", []), "runs": runtime["runs"], "artifacts": result.get("files", []),
        "checks": checks, "score": sum(checks.values()), "max_score": len(checks),
        "failure_types": [label for label, passed in checks.items() if not passed],
        "human_review": {"status": "pending"}, "training_eligible": False,
    }


def archive_runtime(workspace, task_id):
    path = (workspace / "microsyn.sqlite3").resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        from backend.run_records import read_runs

        row = conn.execute("SELECT data,status FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if not row:
            raise ValueError("Task not found")
        task = {**json.loads(row["data"]), "task_status": row["status"]}
        return {"task": task, "runs": read_runs(conn, task_id)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task_id")
    parser.add_argument("--workspace", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = evaluate(archive_runtime(args.workspace, args.task_id))
    except (ValueError, KeyError, sqlite3.Error) as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return int(result["score"] != result["max_score"])


if __name__ == "__main__":
    raise SystemExit(main())
