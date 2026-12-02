import re
from collections.abc import Collection
from functools import lru_cache
from html import unescape
from urllib.parse import quote

import httpx
from pydantic import TypeAdapter, ValidationError

from backend.config import ROOT
from backend.schemas import Intent, KnowledgeTopic, LiteratureResult, Paper, Scenario, SearchKeyword, Strain

DEFAULT_KEYWORDS: dict[str, list[SearchKeyword]] = {
    "soil": ["soil ecology", "nutrient cycling"],
    "water": ["aquatic ecology", "community dynamics"],
    "general": ["functional diversity", "community assembly"],
}
KNOWLEDGE: dict[KnowledgeTopic, str] = {
    "simulation": "Simulation 表示这里的档案、接口与数值均为演示数据。角色和权重用于检验工作流以及比较规则效果。",
    "scoring": "功能规则分由虚构活性、角色多样度和互作指数合成。稳定性指标由权重均衡与互作指数合成。它们用于同一模拟设定下的比较。",
    "interaction": "互作网络用有向边标记抽象输出与输入的匹配，用竞争边标记共享输入。模拟拮抗依赖档案中明确提供的演示标记。",
    "evidence": "DOI 是用于追溯文献的标识。摘要分类可能来自公开文献类型或文本线索。核对实验结论需要查阅原始文章和研究条件。",
    "workflow": "Master 选择任务路径，专业 Agent 调用注册工具。Review 核对来源与计算证据，LangGraph 记录状态，SQLite 保存会话和事件。",
    "modeling": "GSMM 表示基因组尺度代谢网络。FBA 根据化学计量约束和给定目标分析可行通量。本工作台的 SIM 规则分属于另一种演示计算。",
    "ecology": "微生物群落是一组共享环境的微生物。成员之间的关系可从资源使用、生态位和群落变化等角度描述。本工作台支持这些概念及项目用法的简要解释。",
}


def answer_knowledge(topic: KnowledgeTopic, literature: LiteratureResult) -> str:
    paragraphs = [KNOWLEDGE[topic]]
    if literature.papers:
        selected = literature.highlighted or list(range(min(3, len(literature.papers))))
        papers = [literature.papers[index] for index in selected]
        source = "Europe PMC" if literature.retrieval == "online" else "本地方法书目"
        citations = "\n".join(f"- [{p.title.replace('[', '(').replace(']', ')')}]({p.url})" for p in papers)
        paragraphs.append(f"参考资料（{source}）\n\n{citations}")
    return "\n\n".join(paragraphs)


@lru_cache
def catalog() -> tuple[Strain, ...]:
    raw = (ROOT / "data/demo/strains.json").read_text(encoding="utf-8")
    return tuple(TypeAdapter(list[Strain]).validate_json(raw))


@lru_cache
def bibliography() -> tuple[Paper, ...]:
    raw = (ROOT / "data/knowledge/bibliography.json").read_text(encoding="utf-8")
    papers = TypeAdapter(list[Paper]).validate_json(raw)
    if not papers or len({paper.doi.casefold() for paper in papers}) != len(papers) or any(
        not all((paper.doi, paper.title, paper.source, paper.publication, paper.abstract, paper.study_object,
                 paper.evidence_note, paper.verification))
        or not re.fullmatch(r"\d{4}", paper.year) or paper.url != f"https://doi.org/{paper.doi}"
        or paper.abstract_format != "curated_summary"
        or paper.study_type_basis != "curated" or paper.study_type == "unverified"
        for paper in papers
    ):
        raise ValueError("The fixed literature benchmark contains incomplete or duplicate records")
    return tuple(papers)


def eligible_strains(scenario: Scenario, excluded: Collection[str] = ()) -> list[Strain]:
    return [
        strain for strain in catalog()
        if strain.strain_id not in excluded and (scenario == "general" or strain.scenario in {scenario, "general"})
    ]


def query_strain(intent: Intent) -> list[Strain]:
    return eligible_strains(intent.scenario, intent.excluded)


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
    if "review" in pub_types:
        category, basis = "method_background", "metadata"
    elif "research article" in pub_types:
        category, basis = "original_research", "metadata"
    elif re.search(r"\b(we review|this review|perspective)\b", text):
        category, basis = "method_background", "heuristic"
    elif re.search(r"\b(we measured|we sampled|we observed|experimentally|our experiments)\b", text):
        category, basis = "experimental_abstract", "heuristic"
    else:
        category, basis = "unverified", "unknown"
    study_object = "土壤生态样本" if "soil" in text else (
        "水环境生态样本" if "aquatic" in text or "freshwater" in text else "微生物群落"
    )
    notes = {
        "method_background": "综述或方法背景。",
        "original_research": "提供方元数据将其标记为原始研究。",
        "experimental_abstract": "摘要启发式分类。文本有观测或实验表述，证据范围限该论文对象。",
        "unverified": "仅保留元数据与摘要。研究类型需查阅全文。",
    }
    topic_labels = {
        "nutrient cycling": "养分循环", "functional diversity": "功能多样性",
        "community assembly": "群落组装", "community dynamics": "群落动态",
    }
    topics = [label for key, label in topic_labels.items() if key in text]
    note = ("标题与摘要启发式分类。" if basis == "heuristic" and category == "method_background" else "")
    evidence_note = note + notes[category] + (" 标题或摘要涉及" + "、".join(topics) + "。" if topics else "")
    return Paper(
        title=title, doi=doi, url=url, year=str(row.get("pubYear") or ""),
        source="Europe PMC 元数据", abstract=abstract, study_object=study_object,
        abstract_format="provider_excerpt" if abstract else "unavailable", publication=str(row.get("journalTitle") or ""),
        study_type=category, study_type_basis=basis, evidence_note=evidence_note,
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
            try:
                paper = _paper_from_row(row)
            except (ValueError, TypeError, AttributeError):
                continue
            if paper:
                results.setdefault(paper.url.lower(), paper)
        if results:
            return LiteratureResult(papers=list(results.values()), retrieval="online", keywords=keywords, query=query)
        issue = "invalid_response" if rows else "empty_results"
    except httpx.TimeoutException:
        issue = "timeout"
    except httpx.HTTPStatusError:
        issue = "http_error"
    except httpx.HTTPError:
        issue = "network"
    except (ValueError, TypeError, KeyError, AttributeError, ValidationError):
        issue = "invalid_response"
    return LiteratureResult(papers=papers, retrieval="fallback", keywords=keywords, query=query, retrieval_issue=issue)
