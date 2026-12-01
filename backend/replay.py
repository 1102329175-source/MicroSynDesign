import sqlite3
from datetime import datetime
from pathlib import Path

from pydantic import TypeAdapter

from backend.schemas import Community, Intent, Interaction, RemovalComparison, Strain, Task
from backend.simulation import SimulationConfig, historical_profile
from backend.tools.computation import optimize_community, score_from_inputs, scoring_inputs, weight_grid


def read_archived_task(workspace: Path, task_id: str) -> Task | None:
    database = (workspace / "microsyn.sqlite3").resolve()
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as conn:
        row = conn.execute("SELECT data FROM tasks WHERE task_id=?", (task_id,)).fetchone()
    return Task.model_validate_json(row[0]) if row else None


def replay_task(task: Task) -> dict:
    payload = task.intermediate_results
    output = {"task_id": task.task_id, "created_at": task.created_at, "finished_at": task.finished_at}
    if task.finished_at:
        elapsed = datetime.fromisoformat(task.finished_at) - datetime.fromisoformat(task.created_at)
        output["elapsed_seconds"] = elapsed.total_seconds()
    config = historical_profile(payload.get("scoring_config", {}))
    required = {"intent", "plans", "strains", "interactions"}
    if task.task_status != "completed" or not config or not required <= payload.keys():
        return {**output, "status": "unavailable", "reason": "缺少已完成方案或完整的历史数据及配置快照"}
    if payload.get("scoring_version") != config.version:
        return {**output, "status": "mismatch", "reason": "历史版本标签与配置不一致"}

    intent = Intent.model_validate(payload["intent"])
    strains = TypeAdapter(list[Strain]).validate_python(payload["strains"])
    by_id = {strain.strain_id: strain for strain in strains}
    network = TypeAdapter(list[Interaction]).validate_python(payload.get("interactions", []))
    plans = TypeAdapter(list[Community]).validate_python(payload["plans"])
    audited = list(plans)
    if payload.get("removal_comparison"):
        comparison = RemovalComparison.model_validate(payload["removal_comparison"])
        if plans != [comparison.after]:
            return {**output, "status": "mismatch", "reason": "移除产物与保存方案不一致"}
        audited.append(comparison.before)
    if any(plan.score_inputs is None for plan in audited):
        return {**output, "status": "unavailable", "reason": "历史方案缺少逐项评分输入"}

    scores = []
    for plan in audited:
        rows = [by_id.get(member.strain_id) for member in plan.members]
        if any(row is None for row in rows):
            return {**output, "status": "unavailable", "reason": "缺少方案引用的候选快照"}
        ids = {member.strain_id for member in plan.members}
        edges = [edge for edge in network if {edge.source_strain, edge.target_strain} <= ids]
        inputs = scoring_inputs(rows, tuple(m.weight for m in plan.members), edges, intent, config)
        result = score_from_inputs(inputs, config)
        scores.append({
            "community_id": plan.community_id,
            "saved": plan.predicted_function.model_dump(),
            "replayed": result.model_dump(),
            "matches": (inputs == plan.score_inputs and result == plan.predicted_function
                        and edges == plan.interaction_network),
        })
    search = replay_search(payload, strains, network, intent, plans, config)
    verified = all(row["matches"] for row in scores) and search["status"] != "mismatch"
    return {
        **output, "status": "verified" if verified else "mismatch", "scoring_version": config.version,
        "scores": scores, "search": search,
    }


def replay_search(
    payload: dict, strains: list[Strain], network: list[Interaction], intent: Intent,
    plans: list[Community], config: SimulationConfig,
) -> dict:
    scope = payload.get("search_range")
    if scope is None:
        if intent.action in {"explain", "remove"}:
            return {"status": "not_applicable", "reason": "该路径未执行组合枚举"}
        return {"status": "unavailable", "reason": "原记录缺少搜索范围"}
    avoid = set(scope["avoid_members"])
    replayed, count = optimize_community(strains, network, intent, avoid, config=config)
    expected_scope = {
        "member_count": intent.member_count, "excluded": sorted(intent.excluded),
        "avoid_members": sorted(avoid), "candidate_count": len(strains),
        "grid_size": len(weight_grid(intent.member_count, config)), "result_limit": config.result_limit,
    }
    verified = expected_scope == scope and count == payload["evaluations"] and plans == replayed
    return {"status": "verified" if verified else "mismatch", "evaluations": count}
