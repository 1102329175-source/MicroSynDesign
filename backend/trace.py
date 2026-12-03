"""Allowlisted summaries for the public execution inspector."""
from backend.resources import paper_id
from backend.schemas import BaselineResult, LiteratureResult, OptimizationResult, RemovalComparison, ReviewResult
from backend.tools.research import CitationResult, DatasetResult, FileResult, SummaryResult, TableResult, TextResult


def input_summary(state):
    result = {"requirement_length": len(state["requirement"])}
    if state.get("source_task_id"):
        result["source_task_id"] = state["source_task_id"]
    if state.get("intent"):
        result["scenario"] = state["intent"].scenario
        result["member_count"] = state["intent"].member_count
    if state.get("literature"):
        result["evidence_ids"] = [paper_id(paper) for paper in state["literature"].papers]
    return {**result, **counts(state)}


def counts(state):
    return {key + "_count": len(state[key]) for key in ("strains", "plans", "interactions") if key in state}


def output_summary(result):
    summary = counts(result)
    if result.get("execution_plan"):
        summary["execution_plan"] = result["execution_plan"].model_dump()
    if "literature" in result:
        summary["evidence_ids"] = [paper_id(p) for p in result["literature"].papers]
    if "strains" in result:
        summary["strain_ids"] = [s.strain_id for s in result["strains"]]
    if "evaluations" in result:
        summary["evaluations"] = result["evaluations"]
    if result.get("baseline"):
        summary["baseline"] = result["baseline"].model_dump()
    if result.get("audit"):
        summary["checks"] = result["audit"].checks
    if result.get("research_draft"):
        summary["skills"] = [result["research_draft"]["skill"]]
        summary["evidence_count"] = len(result["research_draft"]["records"])
    if result.get("strain_draft"):
        draft = result["strain_draft"]
        summary["skills"] = draft["skills"]
        summary["candidate_count"] = len(draft["candidates"])
    if result.get("research"):
        summary["skills"] = result["research"]["skills"][-1:]
        summary["review_revision"] = result["research"]["audit"]["revision"]
    return summary


def tool_summary(result):
    if isinstance(result, FileResult):
        return result.model_dump(include={"file_id", "logical_path", "version", "size", "sha256"})
    if isinstance(result, CitationResult):
        return result.model_dump()
    if isinstance(result, DatasetResult):
        return {"dataset_id": result.dataset["dataset_id"], "version": result.dataset["version"],
                "verified": result.verified, "entities": result.entities}
    if isinstance(result, SummaryResult):
        return result.model_dump()
    if isinstance(result, TableResult):
        return {"rows": len(result.rows), "truncated": result.truncated}
    if isinstance(result, TextResult):
        return {"characters": len(result.text), "truncated": result.truncated}
    if isinstance(result, LiteratureResult):
        return {"retrieval": result.retrieval, "evidence_ids": [paper_id(p) for p in result.papers]}
    if isinstance(result, list):
        if result and isinstance(result[0], dict) and "acquisition_id" in result[0]:
            return {"sources": [{"provider": item["provider"], "status": item["status"],
                                 "http_status": item["http_status"], "issue": item["issue"],
                                 "candidates": len(item["candidates"])} for item in result]}
        return {"count": len(result)}
    if isinstance(result, str):
        return {"characters": len(result)}
    if isinstance(result, OptimizationResult):
        return {"evaluations": result.evaluations, "plan_count": len(result.plans)}
    if isinstance(result, BaselineResult):
        return {"baseline": result.baseline.model_dump() if result.baseline else None}
    if isinstance(result, ReviewResult):
        return {"checks": result.checks}
    if isinstance(result, RemovalComparison):
        return {"removed": result.removed}
    return {"fields": sorted(result)} if isinstance(result, dict) else {}
