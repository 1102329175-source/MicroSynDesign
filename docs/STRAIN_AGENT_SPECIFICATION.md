# Strain Agent 菌株身份与证据调查

从工作台选择「菌株调查」，或直接提交明确的公开菌株身份调研请求。Master 按已识别的研究领域、保藏号和目录分类名称形成计划。选中领域可以包含针对农业、发酵或其他方向的独立版本。

| 阶段 | 实际工具与产物 |
| --- | --- |
| 选取已审目录 | `search_strain_catalogue`，按领域、名称或保藏编号查询，对已登记的规范化标识去重 |
| 核对出处 | `fetch_strain_record`、`query_taxonomy`、`get_genome_metadata`、`query_strain_evidence` |
| 查阅在线候选 | `discover_strain_metadata` 按已登记来源选择 BacDive、NCBI 或 Europe PMC。请求与状态写入项目候选区 |
| 审核 | `validate_strain_identity`、`validate_strain_evidence` 核对版本、分类与逐条来源。无法通过的档案从发布结果移除，记录一次修订 |
| 交付 | `write_file` 与 `create_artifact` 发布 `candidates.json`、`candidates.csv`、`evidence.csv`、`strain-screening-report.md` |

已登记的数据发现、身份核验、表型证据审阅、组装元数据审阅和功能证据 Skill 有各自的工具权限。此次农业样例使用其中四项，实际调用出现在任务检查器。研究模式使用确定性编排，模拟评分器使用独立的 SIM 档案与旧执行计划。

候选按身份名称及档案编号排列，审阅显示证据适用对象和资料缺口。首批公开身份目录可以支持来源调研，实际效果、健康获益和场景适用须用对应菌株及条件的独立证据。当前档案路线支持组装元数据与引用信息。

评测使用固定的农业身份样本，覆盖路由、16 条身份、1 条组装、1 篇身份相关论文、4 项交付和 Simulation 隔离。 [评测样例](../evaluation/strain/plant-identity.json)
