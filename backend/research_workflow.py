"""A bounded literature review of the curated community-methods corpus."""

import csv
from io import StringIO
import json

from backend.research_methods import METHODS
from backend.research_skills import builtin
from backend.schemas import ExecutionPlan


DATASET = "community-methods-literature"
FIELDS = ("doi", "pmid", "title", "study_object", "claim", "verification", "locator", "scope", "url")


def select_skill(run, name):
    skill = builtin(name)
    if set(skill["tools"]) - set(run.config.tools):
        raise ValueError("Skill exceeds Agent tool permissions")
    record = {key: skill[key] for key in ("name", "version", "source")}
    run.emit("agent_progress", "running", f"使用 Skill {name} · {skill['version']}", snapshot={"skill": record})
    return record


async def plan(run):
    return {
        "execution_plan": ExecutionPlan(route="research", agents=["literature", "review"], evidence="search"),
        "decision_source": "rules",
        "research_plan": {"objective": run.state["requirement"], "scope": "合成微生物群落公开方法和论文证据", "review_revisions": 1},
    }, "已安排方法文献检索、证据表和发布审核"


def table_csv(rows):
    buffer = StringIO(newline="")
    writer = csv.DictWriter(buffer, FIELDS)
    writer.writeheader()
    for row in rows:
        writer.writerow({field: ("'" + row[field] if row[field].startswith(("=", "+", "-", "@", "\t", "\r")) else row[field])
                         for field in FIELDS})
    return buffer.getvalue()


def claim_row(paper, claim):
    return {
        "doi": paper["doi"], "pmid": paper["pmid"], "title": paper["name"], "study_object": claim["study_object"],
        "claim": claim["name"], "verification": claim["verification"], "locator": claim["locator"],
        "scope": claim["scope"], "url": claim["url"],
    }


async def literature(run):
    skill = select_skill(run, "literature-review")
    retrieved = await run.invoke("search_literature")
    versions = await run.invoke("list_datasets")
    selected = next(row for row in versions if row["dataset_id"] == DATASET)
    ref = {key: selected[key] for key in ("dataset_id", "version")}
    inspected = await run.invoke("inspect_dataset", ref)
    publications = await run.invoke("query_scientific_database", {**ref, "entity": "publications"})
    verified_records = []
    draft = []
    for publication in publications:
        publication_ref = {**ref, "publication_id": publication["record_id"]}
        paper = await run.invoke("get_publication_metadata", publication_ref)
        claims = await run.invoke("read_literature", publication_ref)
        verified_records.extend(claim_row(paper, claim) for claim in claims)
        draft.extend(claim_row(paper, claim) for claim in claims if claim["verification"] == "metadata_and_abstract")
    search = {
        "retrieval": retrieved.retrieval, "retrieval_issue": retrieved.retrieval_issue,
        "query": retrieved.query, "keywords": retrieved.keywords,
        "candidates": [
            {"title": paper.title, "doi": paper.doi, "url": paper.url, "source": paper.source}
            for paper in retrieved.papers
        ],
    }
    search_file = await run.invoke("write_file", {
        "path": "literature/search.json", "text": json.dumps(search, ensure_ascii=False, indent=2),
    })
    draft_file = await run.invoke("write_file", {"path": "intermediate/abstract-screen.csv", "text": table_csv(draft)})
    data = {
        "skill": skill, "source": inspected.dataset, "source_ref": ref, "records": verified_records,
        "draft": draft, "publications": [paper["record_id"] for paper in publications],
        "retrieval": {key: search[key] for key in ("retrieval", "retrieval_issue", "query", "keywords")},
        "draft_file": draft_file.file_id, "search_file": search_file.file_id,
    }
    return {"research_draft": data}, f"已提取 {len(verified_records)} 条可定位证据"


def report_text(data, rows, corrections, summary):
    status = data["retrieval"]["retrieval"]
    issue = data["retrieval"]["retrieval_issue"]
    source = data["source_ref"]
    lines = [
        "# 合成微生物群落公开方法调研",
        "本报告整理公开的群落研究方法、研究对象和证据适用范围。采用审核过的固定方法文献集，在线检索记录随任务提供。",
        f"数据集 **{source['dataset_id']}** · **{source['version']}**。"
        f"检索状态 **{status}**" + (f"，原因 **{issue}**。" if issue else "。"),
        f"审核核对了 {len(data['publications'])} 篇文献与 {summary.rows} 条证据记录。",
        f"其中摘要级 {summary.counts.get('metadata_and_abstract', 0)} 条，已核对全文位置 "
        f"{summary.counts.get('full_text', 0)} 条。图表统计证据条目频数。",
        "## 证据与适用范围",
    ]
    for row in rows:
        lines.append(f"- **{row['study_object']}**。{row['claim']} {row['scope']} "
                     f"[{row['locator']}]({row['url']}) · DOI {row['doi']} · PMID {row['pmid']}")
    lines.extend(["## 审核记录", *[f"- {item}" for item in corrections],
                  "固定样本适合方法背景整理，检索范围有限。每条全文核验记录明确标出已核对的原文位置。"])
    return "\n\n".join(lines)


async def review(run):
    data = run.state["research_draft"]
    skill = select_skill(run, "citation-verification")
    verified = await run.invoke("validate_dataset", data["source_ref"])
    draft_table = await run.invoke("read_table", {"file_id": data["draft_file"]})
    citations = []
    for key in data["publications"]:
        check = await run.invoke("validate_citation", {**data["source_ref"], "publication_id": key})
        citations.append(check)
    if not verified.verified or draft_table.truncated or not citations or any(not row.verified or not row.evidence for row in citations):
        raise ValueError("数据集或引用审核未通过")
    expected_draft = list(csv.reader(StringIO(table_csv(data["draft"])), strict=True))
    if draft_table.rows != expected_draft:
        raise ValueError("摘要筛选表与待审记录不一致")
    allowed = {(row.dois[0], row.pmids[0]) for row in citations}
    if any((record["doi"], record["pmid"]) not in allowed for record in data["records"]):
        raise ValueError("证据行未关联已核验书目")
    upgrades = [record for record in data["records"] if record["verification"] == "full_text" and record not in data["draft"]]
    accepted = [*data["draft"], *upgrades]
    corrections = [
        f"摘要筛选通过标识检查。补入 {len(upgrades)} 条已核对全文位置的记录。"
        if upgrades else "摘要筛选通过标识检查。当前快照保留摘要级记录。"
    ]
    updated = await run.invoke("write_file", {"path": "results/evidence.csv", "text": table_csv(accepted)})
    summary = await run.invoke("summarize_table", {"file_id": updated.file_id, "column": "verification"})
    if summary.missing or summary.rows != len(accepted):
        raise ValueError("最终证据表与审核记录不一致")
    chart = await run.invoke("plot_chart", {
        "file_id": updated.file_id, "column": "verification", "output_path": "figures/evidence-levels.png",
    })
    audit_data = {"status": "accepted", "revision": int(bool(upgrades)), "corrections": corrections,
                  "citations": [row.model_dump() for row in citations], "summary": summary.model_dump()}
    audit = await run.invoke("write_file", {"path": "reviews/citations.json", "text": json.dumps(audit_data, ensure_ascii=False)})
    report = report_text(data, accepted, corrections, summary)
    report_file = await run.invoke("write_file", {"path": "results/report.md", "text": report})
    artifacts = []
    for file_id in (data["search_file"], data["draft_file"], updated.file_id, chart.file_id, audit.file_id, report_file.file_id):
        file = await run.invoke("create_artifact", {"file_id": file_id})
        artifacts.append(file.model_dump())
    return {
        "research": {"sources": [data["source"]], "methods": [METHODS[name] for name in ("frequency-counts", "snapshot-integrity")],
                     "skills": [data["skill"], skill],
                     "retrieval": data["retrieval"], "audit": audit_data, "files": artifacts},
        "report": report,
        "reply": f"已审核 {len(citations)} 篇方法文献和 {summary.rows} 条证据。证据表、图表及审核记录可在科研文件中查看。",
    }, "引用和数据集审核通过，已发布研究报告"
