from itertools import combinations, permutations
from math import isclose
from typing import Protocol

from backend.schemas import BaselineResult, Community, Intent, Interaction, Member, Scores, Strain
from backend.simulation import SIMULATION
from backend.tools.knowledge import query_strain

SCENARIOS = {
    "soil": ("土壤养分转化", "模拟资源转化与回收"),
    "water": ("水环境循环", "模拟水环境资源循环"),
    "general": ("通用互补", "模拟模块功能互补"),
}

RELATIONS = {
    "exchange": "交叉喂养", "complement": "代谢互补", "competition": "营养竞争",
    "antagonism": "潜在拮抗", "unknown": "未明确",
}


def analyze_metabolic_interaction(strains: list[Strain]) -> list[Interaction]:
    edges = []
    for left, right in combinations(strains, 2):
        matched = False
        for source, target in ((left, right), (right, left)):
            shared = set(source.metabolic_features.produces) & set(target.metabolic_features.consumes)
            for item in sorted(shared):
                matched = True
                edges.append(Interaction(
                    source_strain=source.strain_id, target_strain=target.strain_id,
                    interaction_type="exchange", metabolite=item,
                    evidence=f"样本规则：{source.strain_id} 的输出接口 {item} 与 {target.strain_id} 的输入接口匹配。",
                ))
        overlap = set(left.metabolic_features.consumes) & set(right.metabolic_features.consumes)
        if overlap:
            edges.append(Interaction(
                source_strain=left.strain_id, target_strain=right.strain_id,
                interaction_type="competition", metabolite="、".join(sorted(overlap)),
                evidence="演示样本包含共同输入接口。规则将其记录为潜在竞争。",
            ))
        if not matched and not overlap:
            distinct = left.role != right.role and left.scenario == right.scenario
            edges.append(Interaction(
                source_strain=left.strain_id, target_strain=right.strain_id,
                interaction_type="complement" if distinct else "unknown", metabolite="",
                evidence="同情景、角色不同的抽象模块。" if distinct else "演示规则未匹配到明确关系。",
            ))
    return edges


def predict_community_function(
    strains: list[Strain], weights: tuple[float, ...], network: list[Interaction], intent: Intent,
) -> Scores:
    if not strains or len(strains) != len(weights) or min(weights) <= 0 or not isclose(sum(weights), 1):
        raise ValueError("Weights must be positive and sum to one")
    weighted_activity = sum(strain.activity * weight for strain, weight in zip(strains, weights))
    role_diversity = len({strain.role for strain in strains}) / len(strains)
    weight_by_id = {strain.strain_id: weight for strain, weight in zip(strains, weights)}
    affinity = SIMULATION.affinity
    interaction_values: dict[tuple[str, str], dict[str, float]] = {}
    for edge in network:
        pair = tuple(sorted((edge.source_strain, edge.target_strain)))
        interaction_values.setdefault(pair, {})[edge.interaction_type] = affinity[edge.interaction_type]
    pair_mass = 0.0
    interaction_sum = 0.0
    for left, right in combinations(weight_by_id, 2):
        mass = weight_by_id[left] * weight_by_id[right]
        values = interaction_values.get(tuple(sorted((left, right))), {})
        interaction_sum += mass * max(-1, min(1, sum(values.values())))
        pair_mass += mass
    interaction_index = (1 + interaction_sum / pair_mass) / 2 if pair_mass else 0.5
    min_weight = min(weights) * len(weights)
    f, s = SIMULATION.function_weights, SIMULATION.stability_weights
    function = 100 * (f["activity"] * weighted_activity + f["diversity"] * role_diversity
                      + f["interaction"] * interaction_index)
    stability = 100 * (s["minimum_weight"] * min_weight + s["interaction"] * interaction_index)
    overall = function * (1 - intent.stability_weight) + stability * intent.stability_weight
    return Scores(function=round(function, 2), stability=round(stability, 2), overall=round(overall, 2))


class SimulationScorer(Protocol):
    def __call__(
        self, strains: list[Strain], weights: tuple[float, ...],
        network: list[Interaction], intent: Intent,
    ) -> Scores: ...


def weight_grid(size: int) -> list[tuple[float, ...]]:
    return [
        tuple(part / SIMULATION.grid_units for part in option)
        for option in sorted({item for p in SIMULATION.grid_partitions[size] for item in permutations(p)})
    ]


def assemble(
    members: list[Strain], weights: tuple[float, ...], network: list[Interaction],
    intent: Intent, scores: Scores,
) -> Community:
    return Community(
        community_id="-".join(s.strain_id for s in members), name="",
        target_function=SCENARIOS[intent.scenario][1], application_context=intent.scenario,
        members=[
            Member(strain_id=strain.strain_id, name=strain.name, role=strain.role, weight=weight)
            for strain, weight in zip(members, weights)
        ],
        interaction_network=network, predicted_function=scores,
        stability_assessment="按相对权重均衡度和抽象互作关系计算的演示指标。",
        design_rationale=f"覆盖 {len({s.role for s in members})} 个演示角色，"
        f"包含 {sum(e.interaction_type == 'exchange' for e in network)} 条有向接口匹配。",
    )


def optimize_community(
    strains: list[Strain], network: list[Interaction], intent: Intent,
    avoid: set[str], scorer: SimulationScorer = predict_community_function,
) -> tuple[list[Community], int]:
    candidates = []
    evaluations = 0
    grid = weight_grid(intent.member_count)
    for group in combinations(strains, intent.member_count):
        group = list(group)
        ids = {strain.strain_id for strain in group}
        if ids == avoid:
            continue
        edges = [edge for edge in network if {edge.source_strain, edge.target_strain} <= ids]
        options = [(scorer(group, weights, edges, intent), weights) for weights in grid]
        evaluations += len(options)
        scores, weights = max(options, key=lambda item: (item[0].overall, item[0].stability))
        candidates.append(assemble(group, weights, edges, intent, scores))
    candidates.sort(key=lambda c: (-c.predicted_function.overall, -c.predicted_function.stability, c.community_id))
    selected = candidates[:SIMULATION.result_limit]
    for index, community in enumerate(selected, start=1):
        community.name = f"模拟方案 {index:02}"
    return selected, evaluations


def evaluate_baseline(intent: Intent, pool: list[Strain], focus: Community | None) -> BaselineResult:
    baseline = None
    comparison = ""
    if focus and intent.action == "remove" and focus.application_context == intent.scenario:
        by_id = {s.strain_id: s for s in query_strain(intent.model_copy(update={"excluded": []}))}
        prior = [m for m in focus.members if m.strain_id in by_id]
        remaining = [m for m in prior if m.strain_id not in intent.excluded]
        lost = [m.strain_id for m in prior if m.strain_id in intent.excluded]

        def evaluate(members):
            entities = [by_id[m.strain_id] for m in members]
            total = sum(m.weight for m in members)
            weights = tuple(m.weight / total for m in members)
            return predict_community_function(entities, weights, analyze_metabolic_interaction(entities), intent)

        if lost and remaining:
            before, after = evaluate(prior), evaluate(remaining)
            comparison = (
                f"从所选模拟方案移除 {'、'.join(lost)} 后，按剩余权重重新归一化。"
                f"规则功能分 {before.function:.2f} → {after.function:.2f}，"
                f"稳定性指标 {before.stability:.2f} → {after.stability:.2f}。"
                "下方方案按当前成员数重新枚举。"
            )
        elif lost:
            comparison = "所选方案的成员均被排除，剩余方案无法评分。"
    elif focus and intent.action == "explain":
        roles = "、".join(f"{m.name}承担{m.role}" for m in focus.members)
        comparison = f"所选方案包含 {roles}。{focus.design_rationale}相对权重来自规则综合分的网格搜索。"
    elif focus and intent.action == "alternative":
        comparison = "替代搜索排除了所选方案的完整成员组合，保留当前情景和约束。"

    if len(pool) >= intent.member_count:
        group = pool[:intent.member_count]
        size = len(group)
        baseline = predict_community_function(group, (1 / size,) * size, analyze_metabolic_interaction(group), intent)
    return BaselineResult(baseline=baseline, comparison=comparison)
