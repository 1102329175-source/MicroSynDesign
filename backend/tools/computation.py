from itertools import combinations, permutations
from math import isclose
from typing import Protocol

from backend.schemas import BaselineResult, Community, Intent, Interaction, Member, RemovalComparison, ScoreInputs, Scores, Strain
from backend.simulation import SIMULATION, SimulationConfig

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
            if target.strain_id in source.inhibits:
                matched = True
                edges.append(Interaction(
                    source_strain=source.strain_id, target_strain=target.strain_id,
                    interaction_type="antagonism", metabolite="",
                    evidence="仅依据内置 SIM 档案中显式声明的模拟拮抗标记。",
                ))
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


def scoring_inputs(
    strains: list[Strain], weights: tuple[float, ...], network: list[Interaction], intent: Intent,
    config: SimulationConfig = SIMULATION,
) -> ScoreInputs:
    ids = {strain.strain_id for strain in strains}
    if (not strains or len(ids) != len(strains) or len(strains) != len(weights)
            or min(weights) <= 0 or not isclose(sum(weights), 1)):
        raise ValueError("Weights must be positive and sum to one")
    weighted_activity = sum(strain.activity * weight for strain, weight in zip(strains, weights))
    role_diversity = len({strain.role for strain in strains}) / len(strains)
    weight_by_id = {strain.strain_id: weight for strain, weight in zip(strains, weights)}
    affinity = config.affinity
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
    return ScoreInputs(
        version=config.version, activity_by_member={strain.strain_id: strain.activity for strain in strains},
        weighted_activity=weighted_activity, role_diversity=role_diversity, interaction_index=interaction_index,
        minimum_weight=min(weights) * len(weights), stability_weight=intent.stability_weight,
    )


def score_from_inputs(values: ScoreInputs, config: SimulationConfig = SIMULATION) -> Scores:
    if values.version != config.version:
        raise ValueError("Scoring inputs and configuration version must match")
    f, s = config.function_weights, config.stability_weights
    function = 100 * (f["activity"] * values.weighted_activity + f["diversity"] * values.role_diversity
                      + f["interaction"] * values.interaction_index)
    stability = 100 * (s["minimum_weight"] * values.minimum_weight + s["interaction"] * values.interaction_index)
    overall = function * (1 - values.stability_weight) + stability * values.stability_weight
    return Scores(function=round(function, 2), stability=round(stability, 2), overall=round(overall, 2))


def predict_community_function(
    strains: list[Strain], weights: tuple[float, ...], network: list[Interaction], intent: Intent,
    config: SimulationConfig = SIMULATION,
) -> Scores:
    return score_from_inputs(scoring_inputs(strains, weights, network, intent, config), config)


def preference_sensitivity(plans: list[Community], config: SimulationConfig = SIMULATION) -> dict[str, list[dict]]:
    def score(plan: Community, weight: float) -> float:
        inputs = plan.score_inputs
        if inputs and inputs.version == config.version:
            return score_from_inputs(inputs.model_copy(update={"stability_weight": weight}), config).overall
        values = plan.predicted_function
        return round(values.function * (1 - weight) + values.stability * weight, 2)

    return {
        preference: sorted(
            ({"community_id": plan.community_id, "overall": score(plan, weight)} for plan in plans),
            key=lambda row: (-row["overall"], row["community_id"]),
        )
        for preference, weight in config.preferences.items()
    }


class SimulationScorer(Protocol):
    def __call__(
        self, strains: list[Strain], weights: tuple[float, ...],
        network: list[Interaction], intent: Intent, config: SimulationConfig,
    ) -> Scores: ...


class SimulationOptimizer(Protocol):
    def __call__(
        self, strains: list[Strain], network: list[Interaction], intent: Intent, avoid: set[str],
        *, config: SimulationConfig,
    ) -> tuple[list[Community], int]: ...


def weight_grid(size: int, config: SimulationConfig = SIMULATION) -> list[tuple[float, ...]]:
    if size in config.grid_partitions:
        return [
            tuple(part / config.grid_units for part in option)
            for option in sorted({item for p in config.grid_partitions[size] for item in permutations(p)})
        ]
    if size < 2 or config.extended_grid != "equal-transfer-v1":
        raise ValueError("No weight grid for this size in the selected scoring snapshot")
    # Start with two units each, then transfer one unit between each ordered pair.
    # There are 1 + n(n-1) configurations, including an exact equal-weight baseline.
    units = [2] * size
    denominator = 2 * size
    grid = [(1 / size,) * size]
    for donor, recipient in permutations(range(size), 2):
        units[donor], units[recipient] = 1, 3
        grid.append(tuple(value / denominator for value in units))
        units[donor] = units[recipient] = 2
    return grid


def assemble(
    members: list[Strain], weights: tuple[float, ...], network: list[Interaction],
    intent: Intent, scores: Scores, config: SimulationConfig = SIMULATION,
) -> Community:
    return Community(
        community_id="-".join(s.strain_id for s in members), name="",
        target_function=SCENARIOS[intent.scenario][1], application_context=intent.scenario,
        members=[
            Member(strain_id=strain.strain_id, name=strain.name, role=strain.role, weight=weight)
            for strain, weight in zip(members, weights)
        ],
        interaction_network=network, predicted_function=scores,
        score_inputs=scoring_inputs(members, weights, network, intent, config),
        stability_assessment="按相对权重均衡度和抽象互作关系计算的演示指标。",
        design_rationale=f"覆盖 {len({s.role for s in members})} 个演示角色，"
        f"包含 {sum(e.interaction_type == 'exchange' for e in network)} 条有向接口匹配。",
    )


def optimize_community(
    strains: list[Strain], network: list[Interaction], intent: Intent,
    avoid: set[str], scorer: SimulationScorer = predict_community_function,
    *, config: SimulationConfig = SIMULATION,
) -> tuple[list[Community], int]:
    candidates = []
    evaluations = 0
    strains = [strain for strain in strains if strain.strain_id not in intent.excluded]
    if intent.member_count > len(strains):
        return [], 0
    grid = weight_grid(intent.member_count, config)
    for group in combinations(strains, intent.member_count):
        group = list(group)
        ids = {strain.strain_id for strain in group}
        if ids == avoid:
            continue
        edges = [edge for edge in network if {edge.source_strain, edge.target_strain} <= ids]
        options = [(scorer(group, weights, edges, intent, config), weights) for weights in grid]
        evaluations += len(options)
        scores, weights = max(options, key=lambda item: (item[0].overall, item[0].stability))
        result = assemble(group, weights, edges, intent, scores, config)
        if scorer is not predict_community_function:
            result.score_inputs = None
        candidates.append(result)
    candidates.sort(key=lambda c: (-c.predicted_function.overall, -c.predicted_function.stability, c.community_id))
    selected = candidates[:config.result_limit]
    for index, community in enumerate(selected, start=1):
        community.name = f"模拟方案 {index:02}"
    return selected, evaluations


def evaluate_baseline(
    intent: Intent, pool: list[Strain], focus: Community | None, network: list[Interaction],
    config: SimulationConfig = SIMULATION,
) -> BaselineResult:
    baseline = None
    comparison = ""
    if focus and intent.action == "alternative":
        comparison = "替代搜索排除了所选方案的完整成员组合，保留当前情景和约束。"

    if len(pool) >= intent.member_count:
        group = pool[:intent.member_count]
        size = len(group)
        ids = {strain.strain_id for strain in group}
        edges = [edge for edge in network if {edge.source_strain, edge.target_strain} <= ids]
        baseline = predict_community_function(group, (1 / size,) * size, edges, intent, config)
    return BaselineResult(baseline=baseline, comparison=comparison)


def compare_removal(
    focus: Community, target: str, pool: list[Strain], network: list[Interaction], intent: Intent,
    config: SimulationConfig = SIMULATION,
) -> RemovalComparison:
    original_ids = {member.strain_id for member in focus.members}
    if (target not in original_ids or len(original_ids) <= 1 or len(original_ids) != len(focus.members)
            or abs(sum(member.weight for member in focus.members) - 1) >= 1e-8):
        raise ValueError("Removal must leave at least one member")
    by_id = {strain.strain_id: strain for strain in pool}

    def evaluate(removed: str | None) -> Community:
        members = [member for member in focus.members if member.strain_id != removed]
        ids = {member.strain_id for member in members}
        total = sum(member.weight for member in members)
        weights = tuple(member.weight / total for member in members)
        strains = [by_id[member.strain_id] for member in members]
        edges = [edge for edge in network if {edge.source_strain, edge.target_strain} <= ids]
        scores = predict_community_function(strains, weights, edges, intent, config)
        return assemble(strains, weights, edges, intent, scores, config)

    before, after = evaluate(None), evaluate(target)
    before.name, after.name = "原成员重算基准", "移除后模拟方案"
    a, b = before.predicted_function, after.predicted_function
    return RemovalComparison(
        removed=target, before=before, after=after,
        comparison=(f"从所选模拟方案移除 {target} 后，按剩余权重重新归一化。"
                    f"使用同一评分版本和偏好重算，规则功能分 {a.function:.2f} → {b.function:.2f}，"
                    f"稳定性指标 {a.stability:.2f} → {b.stability:.2f}。"),
    )
