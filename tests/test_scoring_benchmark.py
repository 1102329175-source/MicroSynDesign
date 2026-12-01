from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.config import Settings
from backend.main import create_app
from backend.replay import read_archived_task, replay_task
from backend.schemas import Intent
from backend.simulation import SIMULATION, SimulationConfig, get_simulation_profile
from backend.tools.computation import analyze_metabolic_interaction, optimize_community
from backend.tools.knowledge import bibliography, catalog, query_strain
from test_workflow import send

FUNCTION_PRIORITY = "simulation-v2-function-priority"


@pytest.mark.parametrize(("field", "value"), [
    ("function_weights", {"activity": 0.9, "diversity": 0.2, "interaction": 0.1}),
    ("stability_weights", {"minimum_weight": 0.5}),
    ("affinity", {"exchange": 1.1}),
    ("preferences", {"balanced": -0.5}),
    ("grid_partitions", {2: [[4, 4]], 3: [[3, 3, 3]], 4: [[2, 2, 2, 2]]}),
    ("result_limit", 0),
    ("version", "unversioned"),
])
def test_profile_schema_rejects_invalid_coefficients(field, value):
    with pytest.raises(ValidationError):
        SimulationConfig.model_validate({**SIMULATION.model_dump(), field: value})


@pytest.mark.parametrize(("version", "ranking"), [
    ("simulation-v1", [("SIM-001-SIM-002-SIM-003", 93.57), ("SIM-002-SIM-003-SIM-004", 88.56),
                       ("SIM-001-SIM-003-SIM-009", 88.03)]),
    (FUNCTION_PRIORITY, [("SIM-001-SIM-002-SIM-003", 91.95), ("SIM-001-SIM-003-SIM-009", 86.26),
                         ("SIM-001-SIM-002-SIM-010", 86.09)]),
])
def test_fixed_search_baseline(version, ranking):
    config = get_simulation_profile(version)
    intent = Intent(scenario="soil", member_count=3, stability_weight=config.preferences["balanced"])
    pool = query_strain(intent)
    edges = analyze_metabolic_interaction(pool)
    plans, count = optimize_community(pool, edges, intent, set(), config=config)
    assert optimize_community(pool, edges, intent, set(), config=config) == (plans, count)
    assert count == 240 and [(p.community_id, p.predicted_function.overall) for p in plans] == ranking
    for plan in plans:
        scores = plan.predicted_function
        assert all(0 <= value <= 100 for value in (scores.function, scores.stability, scores.overall))
        assert sum(m.weight for m in plan.members) == pytest.approx(1)
    limited = Intent(scenario="soil", member_count=3, excluded=["SIM-001"])
    pool = query_strain(limited)
    avoided = {"SIM-002", "SIM-003", "SIM-004"}
    narrower, _ = optimize_community(pool, analyze_metabolic_interaction(pool), limited, avoided, config=config)
    assert narrower and all({m.strain_id for m in p.members} != avoided and "SIM-001" not in
                            {m.strain_id for m in p.members} for p in narrower)
    assert optimize_community(pool[:2], [], limited, set(), config=config) == ([], 0)


def test_archived_scores_and_search_survive_profile_switch(tmp_path, monkeypatch):
    with TestClient(create_app(Settings(tmp_path))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        text = "土壤养分转化，三个成员"
        original, _ = send(client, session, text)
        original_id = original["task_id"]
        plan = original["intermediate_results"]["plans"][0]
        assert "Simulation" in original["final_report"] and "simulation-v1" in original["final_report"]
        assert "书目与摘要核对" in original["final_report"]
    monkeypatch.setenv("MICRO_SCORING_PROFILE", FUNCTION_PRIORITY)
    with TestClient(create_app(Settings(tmp_path))) as client:
        assert client.get("/api/health").json()["scoring_profile"] == FUNCTION_PRIORITY
        fresh, _ = send(client, session, text)
        result = fresh["intermediate_results"]
        assert result["scoring_version"] == FUNCTION_PRIORITY
        assert result["plans"][0]["predicted_function"]["overall"] != plan["predicted_function"]["overall"]
        explanation, _ = send(client, session, "为什么选择这些成员？", plan["community_id"], original_id)
        assert explanation["intermediate_results"]["scoring_version"] == SIMULATION.version
        assert explanation["intermediate_results"]["plans"] == [plan]
        member = plan["members"][0]["strain_id"]
        removal, _ = send(client, session, f"去掉{member}会怎样？", plan["community_id"], original_id)
        assert removal["intermediate_results"]["scoring_version"] == SIMULATION.version
        justified, _ = send(client, session, "推荐另一个组合", plan["community_id"], original_id)
        assert justified["intermediate_results"]["scoring_version"] == FUNCTION_PRIORITY
        assert justified["intermediate_results"]["search_range"]["avoid_members"] == sorted(
            m["strain_id"] for m in plan["members"]
        )
    archived = read_archived_task(tmp_path, original_id)
    assert archived is not None and archived.finished_at
    replay = replay_task(archived)
    assert replay["scoring_version"] == SIMULATION.version and replay["status"] == "verified"
    assert replay["search"] == {"status": "verified", "evaluations": 240}
    assert replay["elapsed_seconds"] >= 0
    for task, search_status in [(fresh, "verified"), (explanation, "not_applicable"), (removal, "not_applicable"),
                                (justified, "verified")]:
        saved = read_archived_task(tmp_path, task["task_id"])
        assert saved is not None
        replayed = replay_task(saved)
        assert replayed["status"] == "verified" and replayed["search"]["status"] == search_status

    tampered = deepcopy(archived.intermediate_results)
    tampered["plans"][0]["predicted_function"]["overall"] = 0
    assert replay_task(archived.model_copy(update={"intermediate_results": tampered}))["status"] == "mismatch"
    incomplete = {name: value for name, value in archived.intermediate_results.items() if name != "search_range"}
    assert replay_task(archived.model_copy(update={"intermediate_results": incomplete}))["search"]["status"] == "unavailable"
    old = {**archived.intermediate_results, "scoring_config": {"version": SIMULATION.version}}
    assert replay_task(archived.model_copy(update={"intermediate_results": old}))["status"] == "unavailable"


def test_fixed_literature_corpus_has_traceable_provenance():
    papers = bibliography()
    assert {p.study_type for p in papers} == {"perspective", "review", "methods", "original_research"}
    assert len(papers) == 4 and len({paper.doi for paper in papers}) == 4
    assert all(p.verification.level == "metadata_and_abstract" and p.abstract_format == "curated_summary"
               and p.evidence_level == "literature_background" and p.url == f"https://doi.org/{p.doi}"
               for p in papers)
    assert all(not strain.literature_refs for strain in catalog())
