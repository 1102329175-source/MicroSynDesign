import re
from functools import lru_cache
from html import unescape
from urllib.parse import quote

import httpx
from pydantic import TypeAdapter, ValidationError

from backend.config import ROOT
from backend.schemas import Intent, LiteratureResult, Paper, SearchKeyword, Strain

DEFAULT_KEYWORDS: dict[str, list[SearchKeyword]] = {
    "soil": ["soil ecology", "nutrient cycling"],
    "water": ["aquatic ecology", "community dynamics"],
    "general": ["functional diversity", "community assembly"],
}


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


def _paper_from_row(row: dict) -> Paper | None:
    title = unescape(re.sub(r"<[^>]*>", "", row.get("title") or "")).strip()
    doi = str(row.get("doi") or "").strip()
    source_id = str(row.get("id") or "")
    source = str(row.get("source") or "")
    if not title or not (doi or (source_id and source)):
        return None
    url = "https://doi.org/" + quote(doi, safe="/") if doi else (
        f"https://europepmc.org/article/{quote(source, safe='')}/{quote(source_id, safe='')}"
    )
    abstract = unescape(re.sub(r"<[^>]*>", " ", row.get("abstractText") or ""))
    abstract = " ".join(abstract.split())[:2000]
    text = f"{title} {abstract}".lower()
    pub_types = " ".join((row.get("pubTypeList") or {}).get("pubType") or []).lower()
    if "review" in pub_types or re.search(r"\b(we review|this review|perspective)\b", text):
        category = "method_background"
    elif re.search(r"\b(we measured|we sampled|we observed|experimentally|our experiments)\b", text):
        category = "experimental_abstract"
    else:
        category = "unverified"
    study_object = "土壤生态样本" if "soil" in text else (
        "水环境生态样本" if "aquatic" in text or "freshwater" in text else "微生物群落"
    )
    notes = {
        "method_background": "综述或方法背景。",
        "experimental_abstract": "摘要有观测或实验表述，证据范围限该论文对象。",
        "unverified": "仅保留元数据与摘要。研究类型需查阅全文。",
    }
    topic_labels = {
        "nutrient cycling": "养分循环", "functional diversity": "功能多样性",
        "community assembly": "群落组装", "community dynamics": "群落动态",
    }
    topics = [label for key, label in topic_labels.items() if key in text]
    evidence_note = notes[category] + (" 标题或摘要涉及" + "、".join(topics) + "。" if topics else "")
    return Paper(
        title=title, doi=doi, url=url, year=str(row.get("pubYear") or ""),
        source="Europe PMC 元数据", abstract=abstract, study_object=study_object,
        study_type=category, evidence_note=evidence_note,
    )


async def search_literature(online: bool, keywords: list[SearchKeyword]) -> LiteratureResult:
    papers = list(bibliography())
    if not online:
        return LiteratureResult(papers=papers, retrieval="local", keywords=keywords)

    terms = " OR ".join(f'"{keyword}"' for keyword in keywords)
    query = (
        f'TITLE_ABS:({terms}) AND TITLE_ABS:("microbial ecology" OR "microbial community" OR "microbial communities")'
        " NOT TITLE_ABS:(toxin* OR pathogen* OR virulence OR infection)"
    )
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(
                "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                params={"query": query, "format": "json", "resultType": "core", "pageSize": 6},
            )
            response.raise_for_status()
            rows = response.json()["resultList"]["result"]
        results = {}
        for row in rows[:6]:
            paper = _paper_from_row(row)
            if paper:
                results.setdefault(paper.url.lower(), paper)
        if results:
            return LiteratureResult(papers=list(results.values()), retrieval="online", keywords=keywords, query=query)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, ValidationError):
        pass
    return LiteratureResult(papers=papers, retrieval="fallback", keywords=keywords, query=query)
