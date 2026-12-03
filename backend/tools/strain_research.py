"""Read-only strain identity, taxonomy and evidence tools for research runs."""

import asyncio

from pydantic import Field

from backend.data_sources import PROVIDERS
from backend.research_files import FilePolicyError
from backend.schemas import ResearchDomain, StructuredOutput
from backend.scientific_data import Identifier, StrainRecord


class StrainSearch(StructuredOutput):
    domain: ResearchDomain | None = None
    term: str = Field(default="", max_length=120)


class RecordRef(StructuredOutput):
    dataset_id: Identifier
    version: Identifier
    record_id: Identifier


class EvidenceReview(StructuredOutput):
    count: int
    verified: bool
    issues: list[str]


def search_catalogue(state, args):
    groups = []
    for entry in state["science"].query("strain_records", domain=args.domain, term=args.term, limit=200):
        identity_data = {key: entry[key] for key in StrainRecord.model_fields if key in entry}
        identity = StrainRecord.model_validate(identity_data)
        keys = {value.normalized for value in identity.identifiers_for_matching()} or {("record", identity.record_id)}
        matches = [position for position, (row, known) in enumerate(groups)
                   if row["name"].casefold() == identity.name.casefold() and known & keys]
        if not matches:
            groups.append((entry, keys))
        else:
            anchor, known = groups[matches[0]]
            keys.update(known)
            for index in reversed(matches[1:]):
                keys.update(groups.pop(index)[1])
            groups[matches[0]] = (anchor, keys)
    return [entry for entry, _ in groups[:25]]


def detail(state, args):
    row = state["science"].strain_detail(args.dataset_id, args.version, args.record_id)
    if row is None:
        raise FilePolicyError("审核目录中没有该编号或版本")
    return row


def query_taxonomy(state, args):
    return detail(state, args)["taxonomy"] or {}


def query_evidence(state, args):
    data = detail(state, args)
    claims = [row for row in data["related"] if row["entity"] in {"evidence_claims", "phenotype_evidence"}]
    return {"claims": claims, "publications": data["publications"]}


def genome_metadata(state, args):
    return [row for row in detail(state, args)["related"] if row["entity"] == "genome_assemblies"]


def validate_identity(state, args):
    row = detail(state, args)
    identity = row["identity"]
    issues = []
    if not row["taxonomy"] or identity["name"] != row["taxonomy"]["name"]:
        issues.append("分类名称与档案关联未一致")
    if not identity["source"]["licence"] or not identity["sha256"]:
        issues.append("缺少来源许可或版本校验值")
    return EvidenceReview(count=1, verified=not issues, issues=issues)


def validate_evidence(state, args):
    evidence = query_evidence(state, args)
    publications = {paper["record_id"] for paper in evidence["publications"]}
    invalid = [row["record_id"] for row in evidence["claims"] if
               row["strain_id"] != args.record_id or row["publication_id"] not in publications or not row["locator"]]
    return EvidenceReview(count=len(evidence["claims"]), verified=not invalid, issues=invalid)


async def acquire_public_identity(state, args):
    if args.dataset_id not in {"plant-research-strain-identities", "bacdive-food-fermentation-identities"}:
        return []
    profile = detail(state, args)
    project = state["research_files"].project_id(state["task_id"])
    service = state["acquisition"]
    identity = profile["identity"]
    requests = []
    if identity["source"]["source_id"] == "bacdive":
        source_id = identity.get("source_record_id") or args.record_id.removeprefix("bacdive-")
        bacdive = PROVIDERS["bacdive"]
        requests.append((bacdive, bacdive.fetch(source_id)))
    tax_id = (profile["taxonomy"] or {}).get("ncbi_tax_id")
    if tax_id:
        ncbi = PROVIDERS["ncbi"]
        requests.append((ncbi, ncbi.search(str(tax_id))))
        assembly = next((row for row in profile["related"] if row["entity"] == "genome_assemblies"), None)
        if assembly:
            requests.append((ncbi, ncbi.fetch(assembly["accession"])))
    accession = identity.get("accession")
    if accession:
        europe = PROVIDERS["europepmc"]
        try:
            requests.append((europe, europe.search(accession)))
        except ValueError:
            pass
    return await asyncio.gather(*(service.fetch(provider, request, project, state["task_id"])
                                  for provider, request in requests))
