# 文献证据与评分回归基准

本基准用于复现第四阶段的 Simulation 评分和证据追溯流程。分数反映虚构档案、抽象接口与配置假设。固定书目的观察适用范围限各论文对象，SIM 档案的 `literature_refs` 为空。

## 固定文献基准

`data/knowledge/bibliography.json` 保存 DOI、期刊、年份、中文摘要概述、研究类型、对象、用途和摘要来源。四条记录于 2026 年 12 月 1 日按元数据和摘要核对。`curated_summary` 表示库中保存的是对原摘要的概述，`metadata_and_abstract` 表示核对范围。全文结论仍待审阅。

| 条目 | 对象 | 用途及核对入口 |
| --- | --- | --- |
| Northen 等，2024，Nature Microbiology，观点文章 | 植物相关群落研究标准 | 数据共享与报告规范背景。[DOI](https://doi.org/10.1038/s41564-024-01833-4) · [摘要](https://pubmed.ncbi.nlm.nih.gov/39478084/) |
| Mehlferber 等，2024，Nature Microbiology，综述 | 多系统中的简化群落模型 | 研究设计、可重复性和伦理背景。[DOI](https://doi.org/10.1038/s41564-024-01827-2) · [摘要](https://pubmed.ncbi.nlm.nih.gov/39478083/) |
| MIMIC，2025，Bioinformatics，软件方法 | 群落动态建模软件 | 模拟、推断和预测工具的比较背景。[DOI](https://doi.org/10.1093/bioinformatics/btaf174) · [摘要](https://pubmed.ncbi.nlm.nih.gov/40408146/) |
| Hardwick 等，2018，Nature Communications，原始研究 | 宏基因组测量的人工 DNA 内参 | 摘要报告该测量体系的内参评估。[DOI](https://doi.org/10.1038/s41467-018-05555-0) · [摘要](https://pubmed.ncbi.nlm.nih.gov/30082706/) |

Demo 默认使用固定书目。在线路径由 Europe PMC 返回主题命中，保存提供方摘要节选和分类依据。网络故障或缺少有效结果时回退到固定书目，并保留 `retrieval_issue`。在线条目的启发式分类保留其来源标记，固定条目提供独立核对记录。

## 评分配置与回归样例

| 版本 | 活性 / 角色多样度 / 互作 | 稳定性权重 `balanced` / `stability_first` / `function_first` | 文件 |
| --- | --- | --- | --- |
| `simulation-v1` | 0.65 / 0.25 / 0.10 | 0.45 / 0.70 / 0.25 | [`simulation.yaml`](../backend/simulation.yaml) |
| `simulation-v2-function-priority` | 0.80 / 0.10 / 0.10 | 0.30 / 0.70 / 0.15 | [`simulation-v2-function-priority.yaml`](../backend/simulation_profiles/simulation-v2-function-priority.yaml) |

两套版本的稳定性组成均为归一化最小权重和互作各占 0.50，使用相同的 `affinity`、权重分区、分母 10 和结果上限 3。`SimulationConfig` 校验系数范围、归一化、必填关系与偏好、网格分区和版本唯一性。默认版本为 `simulation-v1`。用 `MICRO_SCORING_PROFILE` 选择版本并重启后端。数学定义见[技术文档第九章](TECHNICAL_DOCUMENTATION.md#第九章-微生物数据与科学计算)。

固定输入为土壤情景、三成员、`balanced` 偏好、无排除。每个版本使用六个模拟候选，枚举 20 个成员组合，每组合 12 个权重排列，共 240 次。以下综合分由实际求解生成，并固定在 `tests/test_scoring_benchmark.py`。

| 名次 | `simulation-v1` | `simulation-v2-function-priority` |
| --- | --- | --- |
| 1 | 001 / 002 / 003 · 93.57 | 001 / 002 / 003 · 91.95 |
| 2 | 002 / 003 / 004 · 88.56 | 001 / 003 / 009 · 86.26 |
| 3 | 001 / 003 / 009 · 88.03 | 001 / 002 / 010 · 86.09 |

上表编号都带 `SIM-` 前缀。两套配置同时改变了功能分组成和偏好系数。两列差异用于检查配置变化是否可追溯。单独比较综合分偏好时，可查看报告中的敏感性表，表内成员和相对权重固定。

## 归档与复算

已完成的设计记录保存任务 ID、开始和结束时间、评分配置快照、版本、完整候选与互作边、逐案成员权重、评分输入及输出。新建和替代路径还记录成员数、排除编号、原组合、网格规模与实际访问次数。解释使用原方案，移除对照在有完整快照时按原参数重算前后分数，替代设计使用当前参数和原组合排除条件。

```powershell
$taskId = '4dac696cf4df45a5ab55cdd9c9b1f734'
uv run --locked python -m scripts.replay_scoring $taskId --workspace workspace/phase4-demo
```

用实际任务编号和含 `microsyn.sqlite3` 的目录替换示例值。脚本以只读方式读取归档，核对成员权重、评分输入、互作子图和逐案分数。搜索范围齐全时复现搜索规模、排名和方案。`search.status=not_applicable` 表示解释或移除路径未执行组合搜索。旧归档缺少搜索范围时该项为 `unavailable`，逐案评分仍可独立核验。缺少完整配置或评分输入时任务返回 `unavailable`。不一致返回 `mismatch`，退出码为 1。

第四阶段 HTTP 演示任务 `4dac696cf4df45a5ab55cdd9c9b1f734` 已复算三组分数及 240 次搜索。第三阶段归档 `22c8984041cf4c3f940875d7b8bb955b` 已复算三组分数，其搜索范围和结束时间未记录。测试也验证了切换默认配置后仍可复算旧版本。
