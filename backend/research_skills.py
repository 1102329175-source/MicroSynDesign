"""Manifest-only user skills. Tool permission always comes from the Agent registry."""

from hashlib import sha256
import json
import re

from pydantic import Field
import yaml

from backend.schemas import StructuredOutput


class SkillManifest(StructuredOutput):
    name: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=64)
    description: str = Field(min_length=1, max_length=1024)
    metadata: dict[str, str] = Field(default_factory=dict)
    license: str | None = Field(default=None, max_length=240)
    compatibility: str | None = Field(default=None, max_length=500)
    allowed_tools: str | None = Field(default=None, alias="allowed-tools", max_length=500)


BUILTINS = {
    "literature-review": {
        "description": "从公开方法书目识别研究对象，区分摘要和人工核对全文，输出版本化证据表。",
        "instructions": "检索公开主题。绑定审核后的数据集版本。按 DOI 和 PMID 核对每条引用并保留研究对象、范围及原文位置。",
        "tools": ["search_literature", "query_scientific_database", "get_publication_metadata", "read_literature"],
    },
    "citation-verification": {
        "description": "核对文献标识、证据范围和出处，审查候选证据后再发布。",
        "instructions": "比对 DOI、PMID 及证据定位。已有经人工核验的原文记录时补充到证据表，并明确保留摘要级记录。",
        "tools": ["validate_citation", "validate_dataset", "read_table"],
    },
}

STRAIN_SKILLS = {
    "strain-data-discovery": {
        "description": "按已审核身份和领域发现来源记录。",
        "instructions": "输入领域及可选名称。输出目录命中和有来源的在线候选。",
        "tools": ["search_strain_catalogue", "discover_strain_metadata"],
        "references": ["https://api.bacdive.dsmz.de/"],
    },
    "strain-identity-verification": {
        "description": "核对菌株标识、分类关系与来源。",
        "instructions": "输入精确记录、版本。输出可回查的身份核验状态和缺失字段。",
        "tools": ["validate_strain_identity", "validate_strain_evidence"],
        "references": ["https://www.ncbi.nlm.nih.gov/datasets/taxonomy/"],
    },
    "phenotype-evidence-review": {
        "description": "核对表型观察对象及证据出处。",
        "instructions": "输入正式身份。输出逐项证据及适用范围。",
        "tools": ["query_strain_evidence"],
    },
    "genome-metadata-review": {
        "description": "检查已登记的组装元数据。",
        "instructions": "输入正式身份。输出已核对的组装档案和对应菌株。",
        "tools": ["get_genome_metadata"],
        "references": ["https://www.ncbi.nlm.nih.gov/datasets/docs/v2/reference-docs/data-reports/genome-assembly/"],
    },
    "microbial-function-evidence": {
        "description": "区分已报道观察及推断。",
        "instructions": "输入证据和研究语境。输出出处、观察对象、条件及限制。",
        "tools": ["query_strain_evidence"],
    },
}


def builtin(name):
    return {"name": name, "version": "1.0", "source": "builtin", "enabled": True, **(BUILTINS | STRAIN_SKILLS)[name]}


class Skills:
    def __init__(self, store):
        self.store = store

    def list(self, *, all_builtins=False):
        with self.store.connect() as conn:
            imported = [{**json.loads(row["data"]), "enabled": bool(row["enabled"])}
                        for row in conn.execute("SELECT data,enabled FROM research_skills ORDER BY name,version")]
        builtins = (BUILTINS | STRAIN_SKILLS) if all_builtins else BUILTINS
        return [*(builtin(name) for name in builtins), *imported]

    def ingest(self, content):
        if len(content.encode()) > 16000:
            raise ValueError("SKILL.md 超出 16 KB")
        lines = content.splitlines()
        if not lines or lines[0].strip() != "---" or "---" not in lines[1:]:
            raise ValueError("SKILL.md 需要 YAML front matter")
        end = lines.index("---", 1)
        try:
            tokens = yaml.scan("\n".join(lines[1:end]))
            if any(isinstance(token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken)) for token in tokens):
                raise ValueError("YAML 不支持引用或锚点")
            manifest = SkillManifest.model_validate(yaml.safe_load("\n".join(lines[1:end])))
        except yaml.YAMLError as error:
            raise ValueError("SKILL.md front matter 无效") from error
        if manifest.name in BUILTINS or manifest.name in STRAIN_SKILLS:
            raise ValueError("名称已被内置 Skill 使用")
        digest = sha256(content.encode()).hexdigest()
        version = manifest.metadata.get("version", digest[:12])
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,63}", version):
            raise ValueError("版本格式无效")
        description = "\n".join(lines[end + 1:]).strip()
        if not description or "\0" in description:
            raise ValueError("SKILL.md 需要有效正文")
        record = {"name": manifest.name, "version": version, "source": "user-import",
                  "sha256": digest, "description": manifest.description, "instructions": description,
                  "requested_tools": manifest.allowed_tools, "tools": []}
        with self.store.connect(write=True) as conn:
            previous = conn.execute("SELECT data,enabled FROM research_skills WHERE name=? AND version=?",
                                    (manifest.name, version)).fetchone()
            if previous and json.loads(previous["data"])["sha256"] != digest:
                raise ValueError("同名同版本的 Skill 内容不可修改")
            if not previous:
                conn.execute("INSERT INTO research_skills VALUES (?,?,?,0)", (manifest.name, version, json.dumps(record)))
        return {**record, "enabled": bool(previous["enabled"]) if previous else False}

    def activate(self, name, version, enabled):
        with self.store.connect(write=True) as conn:
            updated = conn.execute("UPDATE research_skills SET enabled=? WHERE name=? AND version=?",
                                   (int(enabled), name, version)).rowcount
            if not updated:
                raise KeyError("找不到导入的 Skill")
        return {"name": name, "version": version, "enabled": enabled}
