from html import escape

from backend.schemas import Community, Intent, LiteratureResult, ReviewResult, Strain
from backend.tools.computation import RELATIONS, SCENARIOS


def review(
    pool: list[Strain], plans: list[Community], literature: LiteratureResult,
) -> ReviewResult:
    ids = {strain.strain_id for strain in pool}
    for plan in plans:
        members = {member.strain_id for member in plan.members}
        assert members <= ids
        assert abs(sum(member.weight for member in plan.members) - 1) < 1e-8
        assert all({edge.source_strain, edge.target_strain} <= members for edge in plan.interaction_network)
    return ReviewResult(
        checks=[
            f"已核对 {len(pool)} 条演示实体档案及 {len(plans)} 个组合的成员、权重和边引用。",
            f"记录 {len(literature.papers)} 条方法背景书目。检索路径："
            + {"local": "本地书目", "online": "Europe PMC 元数据", "fallback": "在线未能核对，回退本地书目"}[literature.retrieval]
            + "。",
            "实体特征、规则互作、基准评分及模拟图均标为 Simulation。",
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
    source_task_id: str | None,
) -> str:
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
        "## 候选实体", "| 编号 | 名称 | 功能角色 | 数据来源 |", "| --- | --- | --- | --- |",
        *[f"| {s.strain_id} | {s.name} | {s.role} | {s.source} |" for s in pool],
        "## 方案与规则评分", f"共评估 {evaluations} 组成员与相对权重。分数范围为 0–100。",
        "- 功能分由虚构活性加权值（65%）、角色多样度（25%）和抽象互作指数（10%）组成。",
        "- 稳定性指标由最小成员权重的归一化值（50%）和抽象互作指数（50%）组成。",
        "- 综合分按输入的稳定性权重加权。互作指数基于各成员对的相对权重乘积与规则边评分。",
    ]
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
        "## 参考文献 · 方法背景",
        *[f"- [{p.title.replace('[', '(').replace(']', ')')}]({p.url}) · {p.year} · {p.source}" for p in literature.papers],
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
