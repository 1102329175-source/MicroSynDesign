from html import escape

from backend.schemas import Candidate, Community, DesignRequest, Intent, LiteratureResult, ReviewResult, Strain
from backend.simulation import SIMULATION
from backend.tools.computation import RELATIONS, SCENARIOS, analyze_metabolic_interaction


def review(
    pool: list[Strain], plans: list[Community], literature: LiteratureResult,
) -> ReviewResult:
    ids = {strain.strain_id for strain in pool}
    if any(not strain.source.strip() or strain.literature_refs for strain in pool):
        raise ValueError("模拟档案来源或证据标签不一致")
    allowed_edges = set(edge.model_dump_json() for edge in analyze_metabolic_interaction(pool))
    for plan in plans:
        members = {member.strain_id for member in plan.members}
        if len(members) != len(plan.members) or not members <= ids:
            raise ValueError("方案成员重复或缺少来源")
        if abs(sum(member.weight for member in plan.members) - 1) >= 1e-8:
            raise ValueError("方案权重未归一化")
        expected = set(
            edge.model_dump_json() for edge in analyze_metabolic_interaction(
                [strain for strain in pool if strain.strain_id in members]
            )
        )
        actual = set(edge.model_dump_json() for edge in plan.interaction_network)
        if actual != expected or not actual <= allowed_edges:
            raise ValueError("互作网络与确定性工具结果不一致")
    return ReviewResult(
        checks=[
            f"已核对 {len(pool)} 条演示实体档案及 {len(plans)} 个组合的成员、权重和边引用。",
            f"记录 {len(literature.papers)} 条方法背景书目。检索路径："
            + {"local": "本地书目", "online": "Europe PMC 元数据", "fallback": "在线未能核对，回退本地书目"}[literature.retrieval]
            + "。",
            "实体特征、规则互作、基准评分及模拟图均标为 Simulation。",
            f"论文摘要提示实验的记录 {sum(p.study_type == 'experimental_abstract' for p in literature.papers)} 条。"
            "相关观察限于论文对象，与模拟实体及互作分开记录。",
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
    request: DesignRequest | None,
) -> str:
    function, stability = SIMULATION.function_weights, SIMULATION.stability_weights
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
        f"- 成员数：{intent.member_count}。稳定性指标权重：{intent.stability_weight:.0%}。",
        "- 排除编号：" + ("、".join(intent.excluded) or "无"),
        *([f"- 用户补充条件（原文摘录）：{'、'.join(escape(item, quote=False) for item in request.constraints)}。"
          ] if request and request.constraints else []),
        "## 候选实体", "| 编号 | 名称 | 功能角色 | 数据来源 | 筛选理由 |", "| --- | --- | --- | --- | --- |",
        *[f"| {s.strain_id} | {s.name} | {s.role} | {s.source} | {reasons.get(s.strain_id, '—')} |" for s in pool],
        "## 方案与规则评分", f"共评估 {evaluations} 组成员与相对权重。分数范围为 0–100。",
        f"- 评分规则版本为 `{SIMULATION.version}`。",
        f"- 功能分由虚构活性加权值（{function['activity']:.0%}）、角色多样度（{function['diversity']:.0%}）"
        f"和抽象互作指数（{function['interaction']:.0%}）组成。",
        f"- 稳定性指标由最小成员权重的归一化值（{stability['minimum_weight']:.0%}）"
        f"和抽象互作指数（{stability['interaction']:.0%}）组成。",
        "- 综合分按输入的稳定性权重加权。互作指数基于各成员对的相对权重乘积与规则边评分。",
    ]
    if interaction_explanation:
        parts += ["## 候选池互作解读", interaction_explanation]
    if comparison:
        parts += ["## 多轮对照", comparison]
    if not plans:
        parts.append("在当前约束下，模拟样本池没有可用组合。")
    for plan in plans:
        s = plan.predicted_function
        parts += [
            f"### {plan.name}", f"功能 {s.function:.2f} · 稳定性指标 {s.stability:.2f} · 综合 {s.overall:.2f}",
            plan.design_rationale, "| 编号 | 名称 | 功能角色 | 相对权重 |", "| --- | --- | --- | --- |",
            *[f"| {m.strain_id} | {m.name} | {m.role} | {m.weight:.0%} |" for m in plan.members],
            "#### 互作网络",
            "| 源节点 | 目标节点 | 关系 | 抽象接口 | 计算依据 |",
            "| --- | --- | --- | --- | --- |",
            *[
                f"| {e.source_strain} | {e.target_strain} | {RELATIONS[e.interaction_type]} | {e.metabolite or '—'} | {e.evidence} |"
                for e in plan.interaction_network
            ],
        ]
    parts += [
        "## 证据审核", *[f"- {item}" for item in audit.checks],
        "## 参考文献 · 方法背景与摘要观察",
        *(["检索主题为 " + "、".join(literature.keywords) + "。"] if literature.keywords else []),
        *[f"- [{p.title.replace('[', '(').replace(']', ')')}]({p.url}) · {p.year} · {p.source}"
          + (" · 重点资料" if index in literature.highlighted else "")
          + (f"。{p.study_object}。{p.evidence_note}" if p.evidence_note else "")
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
