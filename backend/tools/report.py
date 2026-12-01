from html import escape
from urllib.parse import unquote, urlparse

from backend.schemas import Candidate, Community, DesignRequest, Intent, Interaction, LiteratureResult, RemovalComparison, ReviewResult, Strain
from backend.simulation import SimulationConfig
from backend.tools.computation import RELATIONS, SCENARIOS, score_from_inputs, scoring_inputs
from backend.tools.knowledge import bibliography, catalog


def validate_literature(literature: LiteratureResult) -> None:
    papers = literature.papers
    if len({p.url.lower() for p in papers}) != len(papers) or any(
        not 0 <= item < len(papers) for item in literature.highlighted
    ):
        raise ValueError("文献引用重复或下标无效")
    local = {(p.url, p.doi, p.title, p.source) for p in bibliography()}
    for paper in papers:
        parsed = urlparse(paper.url)
        if not paper.title.strip() or not paper.source.strip():
            raise ValueError("文献缺少标题或出处")
        if literature.retrieval != "online":
            if (paper.url, paper.doi, paper.title, paper.source) not in local:
                raise ValueError("文献与随附书目不符")
        elif paper.source != "Europe PMC 元数据" or (
            (parsed.netloc != "doi.org" or unquote(parsed.path.lstrip("/")) != paper.doi)
            if paper.doi else (parsed.netloc != "europepmc.org" or not parsed.path.startswith("/article/"))
        ):
            raise ValueError("文献缺少可追溯的 Europe PMC 标识")


def review(
    pool: list[Strain], plans: list[Community], literature: LiteratureResult,
    network: list[Interaction], intent: Intent,
    focus: Community | None = None, removal: RemovalComparison | None = None,
    *, config: SimulationConfig | None,
) -> ReviewResult:
    validate_literature(literature)
    known = {strain.strain_id: strain for strain in catalog()}
    by_id = {strain.strain_id: strain for strain in pool}
    ids = set(by_id)
    if len(by_id) != len(pool) or any(
        not strain.source.strip() or strain.literature_refs or strain != known.get(strain.strain_id) for strain in pool
    ):
        raise ValueError("模拟档案来源或证据标签不一致")
    if any(edge.source_strain == edge.target_strain or {edge.source_strain, edge.target_strain} - ids for edge in network):
        raise ValueError("工具互作网络存在无效端点")
    if removal:
        before = {m.strain_id: m.weight for m in removal.before.members}
        after = {m.strain_id: m.weight for m in removal.after.members}
        original = {m.strain_id: m.weight for m in focus.members} if focus else {}
        remaining = set(before) - {removal.removed}
        mass = sum(before[mid] for mid in remaining)
        if (plans != [removal.after] or removal.removed not in before or set(before) != set(original)
                or set(after) != remaining or mass <= 0
                or any(abs(weight - original[mid]) >= 1e-8 for mid, weight in before.items())
                or any(abs(weight - before[mid] / mass) >= 1e-8 for mid, weight in after.items())):
            raise ValueError("移除前后成员或归一化权重不一致")
    if intent.action == "alternative" and focus:
        original_ids = {m.strain_id for m in focus.members}
        if any({m.strain_id for m in plan.members} == original_ids for plan in plans):
            raise ValueError("替代方案重复了原组合")
    audited = [*plans, removal.before] if removal else plans
    for plan in audited:
        members = {member.strain_id for member in plan.members}
        if len(members) != len(plan.members) or not members <= ids:
            raise ValueError("方案成员重复或缺少来源")
        if abs(sum(member.weight for member in plan.members) - 1) >= 1e-8:
            raise ValueError("方案权重未归一化")
        if intent.action in {"design", "alternative", "remove"} and (
            not removal or plan is not removal.before
        ) and members.intersection(intent.excluded):
            raise ValueError("方案包含已排除成员")
        if intent.action in {"design", "alternative"} and len(members) != intent.member_count:
            raise ValueError("方案成员数量不符合请求")
        if any((m.name, m.role) != (by_id[m.strain_id].name, by_id[m.strain_id].role) for m in plan.members):
            raise ValueError("方案成员标签与档案不一致")
        expected = {edge.model_dump_json() for edge in network if {edge.source_strain, edge.target_strain} <= members}
        actual = set(edge.model_dump_json() for edge in plan.interaction_network)
        if actual != expected or len(actual) != len(plan.interaction_network):
            raise ValueError("互作网络与确定性工具结果不一致")
        values = plan.score_inputs
        if intent.action != "explain" and (config is None or values is None or values.version != config.version):
            raise ValueError("当前方案缺少有效版本的评分输入")
        if values and config:
            expected_inputs = scoring_inputs(
                [by_id[member.strain_id] for member in plan.members],
                tuple(member.weight for member in plan.members),
                plan.interaction_network,
                intent.model_copy(update={"stability_weight": values.stability_weight})
                if intent.action == "explain" else intent, config,
            )
            if values != expected_inputs or plan.predicted_function != score_from_inputs(values, config):
                raise ValueError("评分或输入与规则不一致")
    return ReviewResult(
        checks=[
            f"已核对 {len(pool)} 条演示实体档案及 {len(plans)} 个组合的成员、权重和边引用。",
            f"记录 {len(literature.papers)} 条方法背景书目。检索路径："
            + {"local": "本地书目", "online": "Europe PMC 元数据", "fallback": "在线未能核对，回退本地书目"}[literature.retrieval]
            + "。",
            "实体特征、规则互作、基准评分及模拟图均标为 Simulation。",
            f"论文摘要提示实验的记录 {sum(p.study_type == 'experimental_abstract' for p in literature.papers)} 条。"
            "相关观察限于论文对象，与模拟实体及互作分开记录。审核校验来源记录，无逐篇全文核验。",
        ],
        limitations=[
            "相对权重和分数来自虚构数据与确定性规则，缺乏实测校准和预测精度估计。",
            "背景文献与模拟编号之间没有实证关系。抽象接口也没有对应的真实代谢物。",
            "可比较不同权重、成员数与边规则下的排序敏感性，并保留各场景的计算版本。",
        ],
    )


def generate_design_report(
    task_id: str, text: str, intent: Intent, pool: list[Strain], plans: list[Community],
    literature: LiteratureResult, audit: ReviewResult, evaluations: int, comparison: str,
    source_task_id: str | None, candidates: list[Candidate], interaction_explanation: str,
    request: DesignRequest | None, scoring_config: dict, sensitivity: dict,
    removal: RemovalComparison | None, search_range: dict | None,
) -> str:
    function, stability = scoring_config.get("function_weights", {}), scoring_config.get("stability_weights", {})
    reasons = {candidate.strain.strain_id: candidate.reason + (" · 重点检查" if candidate.prioritized else "")
               for candidate in candidates}
    parts = [
        "# MicroSynDesign 群落设计报告",
        "> **Simulation · 虚构实体、抽象接口和规则评分**",
        f"任务编号：{task_id}",
        *([f"来源任务：{source_task_id}"] if source_task_id else []),
        "## 设计需求",
        "\n".join("> " + escape(line, quote=False) for line in text.splitlines()),
        "## 输入与约束",
        f"- 场景：{SCENARIOS[intent.scenario][0]}。目标：{SCENARIOS[intent.scenario][1]}。",
        f"- 意图成员数：{intent.member_count}。稳定性指标权重：{intent.stability_weight:.0%}。",
        "- 排除编号：" + ("、".join(intent.excluded) or "无"),
        *([f"- 用户补充条件（原文摘录）：{'、'.join(escape(item, quote=False) for item in request.constraints)}。"
          ] if request and request.constraints else []),
        "## 候选实体", "| 编号 | 名称 | 功能角色 | 数据来源 | 筛选理由 |", "| --- | --- | --- | --- | --- |",
        *[f"| {s.strain_id} | {s.name} | {s.role} | {s.source} | {reasons.get(s.strain_id, '—')} |" for s in pool],
        "## 方案与规则评分", f"共评估 {evaluations} 组成员与相对权重。分数范围为 0–100。",
        f"- 评分规则版本为 `{scoring_config.get('version', '未记录')}`。",
    ]
    if function and stability:
        parts += [
            f"- 功能分由虚构活性加权值（{function['activity']:.0%}）、角色多样度（{function['diversity']:.0%}）"
            f"和抽象互作指数（{function['interaction']:.0%}）组成。",
            f"- 稳定性指标由最小成员权重的归一化值（{stability['minimum_weight']:.0%}）"
            f"和抽象互作指数（{stability['interaction']:.0%}）组成。",
            "- 综合分按输入的稳定性权重加权。互作指数基于各成员对的相对权重乘积与规则边评分。",
        ]
    if search_range:
        parts += [
            f"搜索范围为 {search_range['candidate_count']} 位候选、{search_range['member_count']} 位成员、"
            f"每组合 {search_range['grid_size']} 个网格权重，最多保留 {search_range['result_limit']} 个方案。",
            "原组合排除：" + ("、".join(search_range["avoid_members"]) or "无"),
        ]
    if interaction_explanation:
        parts += ["## 候选池互作解读", interaction_explanation]
    if comparison:
        parts += ["## 多轮对照", comparison]
    if removal:
        values = removal.before.predicted_function
        parts.append(f"重算基准有 {len(removal.before.members)} 位原成员，综合分 {values.overall:.2f}。"
                     f"重算后保留 {len(removal.after.members)} 位成员。")
    if not plans:
        parts.append("在当前约束下，模拟样本池没有可用组合。")
    for plan in plans:
        s = plan.predicted_function
        inputs = plan.score_inputs
        parts += [
            f"### {plan.name}", f"功能 {s.function:.2f} · 稳定性指标 {s.stability:.2f} · 综合 {s.overall:.2f}",
            plan.design_rationale,
            *(["评分输入记录 "
               f"加权活性 {inputs.weighted_activity:.6f}、角色多样度 {inputs.role_diversity:.6f}、"
               f"互作指数 {inputs.interaction_index:.6f}、归一化最小权重 {inputs.minimum_weight:.6f}。"]
              if inputs else ["历史结果保留原评分。该记录缺少逐项评分输入。"]),
            "| 编号 | 名称 | 功能角色 | 相对权重 | 模拟活性 |", "| --- | --- | --- | --- | --- |",
            *[f"| {m.strain_id} | {m.name} | {m.role} | {m.weight:.4%} | "
              + (str(inputs.activity_by_member.get(m.strain_id, "—")) if inputs else "—") + " |"
              for m in plan.members],
            "#### 互作网络",
            "| 源节点 | 目标节点 | 关系 | 抽象接口 | 计算依据 |",
            "| --- | --- | --- | --- | --- |",
            *[
                f"| {e.source_strain} | {e.target_strain} | {RELATIONS[e.interaction_type]} | {e.metabolite or '—'} | {e.evidence} |"
                for e in plan.interaction_network
            ],
        ]
    if sensitivity and plans:
        parts += ["## 偏好敏感性", "各方案成员和相对权重固定，仅改变综合评分中的稳定性权重。",
                  "| 偏好 | 方案 ID | 综合分 |", "| --- | --- | --- |",
                  *[f"| {preference} | {item['community_id']} | {item['overall']:.2f} |"
                    for preference, rank in sensitivity.items() for item in rank]]
    parts += [
        "## 证据审核", *[f"- {item}" for item in audit.checks],
        "## 参考文献 · 方法背景与摘要观察",
        *(["检索主题为 " + "、".join(literature.keywords) + "。"] if literature.keywords else []),
        *([f"检索降级原因记录为 {literature.retrieval_issue}。"] if literature.retrieval_issue else []),
        *[f"- [{p.title.replace('[', '(').replace(']', ')')}]({p.url}) · {p.year} · {p.source}"
          + (f" · {p.publication}" if p.publication else "")
          + (" · 重点资料" if index in literature.highlighted else "")
          + (f"。{p.study_object}。{p.evidence_note}" if p.evidence_note else "")
          + (f"（[书目与摘要核对]({p.verification.abstract_url})，{p.verification.checked_on}）" if p.verification else "")
          for index, p in enumerate(literature.papers)],
        "## 不确定性与后续验证", *[f"- {item}" for item in audit.limitations],
    ]
    return "\n\n".join(
        "\n".join(line for line in group) for group in _paragraphs(parts)
    ) + "\n"


def _paragraphs(lines: list[str]):
    previous = []
    for line in lines:
        if previous and not (
            (line.startswith("|") and previous[-1].startswith("|"))
            or (line.startswith("- ") and previous[-1].startswith("- "))
            or (line.startswith("> ") and previous[-1].startswith("> "))
        ):
            yield previous
            previous = []
        previous.append(line)
    if previous:
        yield previous
