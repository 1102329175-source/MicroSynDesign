import json
from functools import lru_cache

import httpx
from pydantic import TypeAdapter, ValidationError

from backend.config import ROOT
from backend.schemas import Intent, LiteratureResult, Paper, Strain


@lru_cache
def catalog() -> tuple[Strain, ...]:
    raw = (ROOT / "data/demo/strains.json").read_text(encoding="utf-8")
    return tuple(TypeAdapter(list[Strain]).validate_json(raw))


@lru_cache
def bibliography() -> tuple[Paper, ...]:
    raw = (ROOT / "data/knowledge/bibliography.json").read_text(encoding="utf-8")
    return tuple(TypeAdapter(list[Paper]).validate_json(raw))


def query_strain(intent: Intent) -> list[Strain]:
    return [
        strain for strain in catalog()
        if strain.strain_id not in intent.excluded and
        (intent.scenario == "general" or strain.scenario in {intent.scenario, "general"})
    ]


def extract_strain_features(strains: list[Strain]) -> dict:
    return {
        "catalog": "模拟样本 v1",
        "roles": sorted({strain.role for strain in strains}),
        "interfaces": sorted({
            key for strain in strains
            for key in strain.metabolic_features.consumes + strain.metabolic_features.produces
        }),
    }


async def search_literature(online: bool) -> LiteratureResult:
    papers = list(bibliography())
    if not online:
        return LiteratureResult(papers=papers, retrieval="local")

    query = " OR ".join(f'DOI:"{paper.doi}"' for paper in papers)
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params={"query": query, "format": "json", "pageSize": len(papers)},
            )
            response.raise_for_status()
            rows = response.json()["resultList"]["result"]
        by_doi = {str(row.get("doi", "")).lower(): row for row in rows}
        if not all(paper.doi in by_doi for paper in papers):
            return LiteratureResult(papers=papers, retrieval="fallback")
        verified = [
            Paper(
                title=by_doi[paper.doi].get("title") or paper.title,
                year=str(by_doi[paper.doi].get("pubYear") or paper.year),
                doi=paper.doi, url=paper.url, source="Europe PMC 元数据",
            )
            for paper in papers
        ]
        return LiteratureResult(papers=verified, retrieval="online")
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, ValidationError):
        return LiteratureResult(papers=papers, retrieval="fallback")
