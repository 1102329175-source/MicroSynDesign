"""Versioned strain documentation research. These records stay outside Simulation."""

import csv
from io import StringIO
import json
import re

from backend.research_workflow import select_skill
from backend.research_methods import METHODS
from backend.schemas import ExecutionPlan


DOMAIN_LABELS = {
    "probiotics": "益生菌", "agriculture": "农业与植物", "food_fermentation": "食品发酵",
    "environment": "环境与生态", "industry": "工业微生物", "synthetic_communities": "合成群落",
}
DOMAIN_TERMS = {
    "probiotics": ("益生菌", "probiotic"), "agriculture": ("土壤", "植物", "农业", "soil", "plant"),
    "food_fermentation": ("食品", "乳品", "food", "yogurt"), "environment": ("水环境", "生态修复", "environment"),
    "industry": ("工业", "industry"), "synthetic_communities": ("合成群落", "synthetic community"),
}
RECORD_KEYS = ("dataset_id", "version", "record_id")
REPORT = "results/strain-screening-report.md"


def preferred_domain(text):
    lowered = text.casefold()
    return next((key for key, terms in DOMAIN_TERMS.items() if any(term in lowered for term in terms)), None)


def is_strain_request(text):
    return ("模拟" not in text and "simulation" not in text.casefold()
            and any(word in text for word in ("菌株", "菌种", "保藏"))
            and any(word in text for word in ("检索", "调查", "查询", "调研", "核对", "核验"))
            and bool(preferred_domain(text) or any(word in text for word in ("真实", "保藏", "公开", "BacDive", "NCBI"))))


def identity_term(text, catalogue):
    match = re.search(r"\b(?:DSM|ATCC|NBRC|JCM|CCUG|LMG|CIP) [A-Z0-9-]{1,20}\b", text, flags=re.I)
    if match:
        return match[0].upper()
    lowered = text.casefold()
    names = {row["name"] for row in catalogue.query("taxonomy", limit=200)}
    known = next((name for name in sorted(names, key=lambda value: (-len(value), value))
                  if re.search(r"(?<![a-z])" + re.escape(name.casefold()) + r"(?![a-z])", lowered)), "")
    if known:
        return known
    if re.search(r"[\u4e00-\u9fff]", text):
        match = re.search(r"(?<![A-Za-z])[A-Z][a-z]{3,} [a-z]{3,}(?![A-Za-z])", text)
        if match:
            return match[0]
    return ""


def reference(row):
    return {key: row[key] for key in RECORD_KEYS}


async def plan(run):
    text = run.state["requirement"]
    domain = run.state.get("research_domain") or preferred_domain(text)
    return {
        "execution_plan": ExecutionPlan(route="strain_research", agents=["strain", "review"], evidence="search"),
        "decision_source": "rules",
        "research_plan": {"objective": text, "domain": domain, "identity_term": identity_term(text, run.state["science"]),
                          "review_revisions": 1, "sort": "归档身份与出处"},
    }, "已规划菌株身份与证据调研"


async def strain(run):
    spec = run.state["research_plan"]
    skills = [select_skill(run, name) for name in (
        "strain-data-discovery", "genome-metadata-review",
        "phenotype-evidence-review" if spec["domain"] == "agriculture" else "microbial-function-evidence",
    )]
    records = await run.invoke("search_strain_catalogue", {"domain": spec["domain"], "term": spec["identity_term"]})
    candidates = []
    for row in records:
        ref = reference(row)
        detail = await run.invoke("fetch_strain_record", ref)
        taxonomy = await run.invoke("query_taxonomy", ref)
        genome = await run.invoke("get_genome_metadata", ref)
        evidence = await run.invoke("query_strain_evidence", ref)
        if spec["domain"]:
            claims = [claim for claim in evidence["claims"] if claim.get("domain") == spec["domain"]
                      or (claim.get("domain") is None and claim["evidence_level"] == "bibliographic")]
            publication_ids = {claim["publication_id"] for claim in claims}
            evidence = {"claims": claims, "publications": [paper for paper in evidence["publications"]
                                                           if paper["record_id"] in publication_ids]}
        gaps = []
        if not genome:
            gaps.append("未收录经过核对的组装元数据")
        if not any(claim["entity"] == "phenotype_evidence" and claim.get("domain") == spec["domain"] for claim in evidence["claims"]):
            gaps.append("缺少对应研究领域和菌株的表型证据")
        if not any(x["entity"] == "biosafety_records" for x in detail["related"]):
            gaps.append("目录未收录生物安全来源记录")
        candidates.append({**ref, "identity": detail["identity"], "taxonomy": taxonomy, "genomes": genome,
                           "evidence": evidence, "missing": gaps,
                           "reason": "按已审目录的研究领域或身份命中，保留资料缺口供后续核验"})
    acquisitions = []
    if records and run.state["science_online"]:
        acquisitions = await run.invoke("discover_strain_metadata", reference(records[0]))
    await run.invoke("write_file", {"path": "intermediate/strain-discovery.json",
                                    "text": json.dumps({"matches": len(records), "acquisitions": acquisitions}, ensure_ascii=False)})
    return {"strain_draft": {"candidates": candidates, "skills": skills, "acquisitions": acquisitions}}, (
        f"已查阅 {len(candidates)} 份真实来源身份档案"
    )


def csv_output(headers, rows):
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([("'" + value) if str(value).startswith(("=", "+", "-", "@", "\t", "\r")) else value
                         for value in row])
    return buffer.getvalue()


def candidate_table(candidates):
    return csv_output(("record_id", "taxonomy", "accession", "dataset", "version", "source_url", "assembly_records",
                       "evidence_records", "missing"), (
        (row["record_id"], row["identity"]["name"], row["identity"].get("accession") or "",
         row["dataset_id"], row["version"], row["identity"]["url"], len(row["genomes"]),
         len(row["evidence"]["claims"]), " / ".join(row["missing"]))
        for row in candidates
    ))


def evidence_table(candidates):
    return csv_output(("strain_id", "claim_id", "publication_id", "evidence_level", "domain", "host", "conditions",
                       "observed_outcome", "scope", "locator", "source_url"), (
        (row["record_id"], item["record_id"], item["publication_id"], item["evidence_level"],
         item.get("domain") or "", item.get("host") or "", item.get("conditions") or "", item.get("outcome") or "",
         item["scope"], item["locator"], item["url"])
        for row in candidates for item in row["evidence"]["claims"]
    ))


def render_report(spec, rows, audit, online):
    domain = DOMAIN_LABELS.get(spec["domain"], "全部已审核领域")
    lines = ["# 菌株身份与证据调研", f"研究范围为 **{domain}**。已通过来源审核的身份档案共 {len(rows)} 条。",
             "候选用于查证所列身份和资料。列表按档案名称排序，应用判断需要该菌株在对应条件下的独立证据。",
             "## 档案与资料缺口"]
    for row in rows:
        identity = row["identity"]
        accession = identity.get("accession") or identity.get("designation") or row["record_id"]
        lines.append(f"- {identity['name']} · {accession} · 组装元数据 {len(row['genomes'])} 条 · "
                     f"关联证据 {len(row['evidence']['claims'])} 条。"
                     + "。".join(row["missing"]) + f"。 [来源]({identity['url']})")
    if not rows:
        lines.append("所选领域和身份在当前审核目录中没有命中。")
    lines.extend(["## 来源核验", f"已记录 {len(online)} 次在线候选查询。详情见过程文件。",
                  f"审核移除了 {len(audit['rejected'])} 条关联或来源未能通过校验的记录。"])
    for record in online:
        lines.append(f"- {record['provider']} · {record['status']} · "
                     f"{record['http_status'] or record['issue'] or '无响应状态'} · {len(record['candidates'])} 条候选。")
    return "\n\n".join(lines)


async def review(run):
    draft = run.state["strain_draft"]
    skill = select_skill(run, "strain-identity-verification")
    approved, rejected = [], []
    for row in draft["candidates"]:
        ref = reference(row)
        identity = await run.invoke("validate_strain_identity", ref)
        evidence = await run.invoke("validate_strain_evidence", ref)
        if identity.verified and evidence.verified:
            approved.append(row)
        else:
            rejected.append({**ref, "issues": [*identity.issues, *evidence.issues]})
    approved.sort(key=lambda row: (row["identity"]["name"], row["record_id"]))
    audit = {"status": "accepted", "revision": int(bool(rejected)), "rejected": rejected}
    report = render_report(run.state["research_plan"], approved, audit, draft["acquisitions"])
    await run.invoke("write_file", {"path": "reviews/strain-review.json", "text": json.dumps(audit, ensure_ascii=False)})
    outputs = {
        "results/candidates.json": json.dumps(approved, ensure_ascii=False, separators=(",", ":")),
        "results/candidates.csv": candidate_table(approved),
        "results/evidence.csv": evidence_table(approved),
        REPORT: report,
    }
    files = []
    for path, content in outputs.items():
        saved = await run.invoke("write_file", {"path": path, "text": content})
        result = await run.invoke("create_artifact", {"file_id": saved.file_id})
        files.append(result.model_dump())
    sources = {(row["dataset_id"], row["version"]): row["identity"] for row in approved}
    issues = sorted({row["issue"] for row in draft["acquisitions"] if row["issue"]})
    return {"research": {"skills": [*draft["skills"], skill], "files": files, "audit": audit,
                         "sources": [{"dataset_id": dataset, "version": version, "source": row["source"],
                                      "sha256": row["sha256"]} for (dataset, version), row in sources.items()],
                         "methods": [METHODS["strain-identity-audit"]],
                         "retrieval": {"retrieval": "candidate" if draft["acquisitions"] else "local",
                                                       "retrieval_issue": ", ".join(issues) or None},
                         "acquisitions": draft["acquisitions"], "candidate_count": len(approved)},
            "report": report,
            "reply": f"已核对 {len(approved)} 条菌株身份档案。候选表、证据及资料缺口已发布到交付产物。"}, (
        "菌株身份与文献归属审核完成"
    )
