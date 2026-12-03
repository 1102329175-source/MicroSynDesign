# 科学数据来源与领域模型

科学数据使用独立的 SQLite 目录。六类研究领域可独立维护数据集版本，包括益生菌、农业与植物、食品发酵、环境与生态、工业及合成群落。领域标签用于组织研究语境。益生健康获益声明须关联到菌株、宿主、使用条件和报告的健康结局，且证据类型与一般功能、计算推断分开。

## 首批样本

| 数据集 | 已导入身份 | 补充依据 |
| --- | --- | --- |
| `plant-research-strain-identities@2026-12-03` | 16 条菌株身份和 3 条物种分类 | 1 条 NCBI 组装元数据、1 篇论文及其菌株身份出处。档案范围覆盖经核对的 Bacillus subtilis、Azotobacter chroococcum 和 Rhizobium leguminosarum。 |
| `bacdive-food-fermentation-identities@2026-12-03` | 4 条菌株身份和 4 条分类 | 沿用第六阶段发酵档案 |

首批农业数据源响应的 SHA-256 保存在随库投影内。DSM 10 的批量和单条 API 响应下载曾中断，身份使用 DSMZ 的公开 BacDive 档案交叉核对。其余条目来自实际 API 投影。NCBI 组装与 168 菌株按已报道菌株标识核对，文献只用于定位身份。 [BacDive 样本](https://bacdive.dsmz.de/strain/1172) · [NCBI 组装记录](https://www.ncbi.nlm.nih.gov/datasets/genome/GCF_000009045.1/) · [原始论文](https://www.nature.com/articles/36786)

## 数据契约

- `taxonomy` 与 `strain_records` 关联。兼容早期主编号和等价编号，同时支持类型化保藏号、BacDive、NCBI Taxonomy、组装和 GenBank 标识。TaxID 与组装号有各自的对象层级。目录入库校验身份、分类、出处、许可及版本。
- `genome_assemblies` 关联到已登记菌株，可另存记录级来源。`functional_annotations`、`metabolic_pathways`、`biosafety_records` 以来源和语境关联到菌株，首批样本暂无这些记录。
- `evidence_claims` 与 `phenotype_evidence` 引用文献与适用对象。文献书目独立保存。首批农业样本的证据属于身份追溯。
- 独立科学库 `v2` 新增 `data_acquisitions`，保存候选投影、请求状态和原始响应。候选从有作用域的项目任务查询。正式版本经离线导入，保留原有的版本、校验值和入库日志。

## 官方来源与许可

| Provider | 接入范围 |
| --- | --- |
| BacDive | v2 详情、物种与保藏号检索请求。当前身份作业读取已登记条目的详情。样本使用 CC BY 4.0 并附原始链接。 [API](https://api.bacdive.dsmz.de/) · [使用条件](https://bacdive.dsmz.de/about) |
| NCBI Datasets | 分类与组装报告元数据。核对字段时保留原资源及来源条件。 [REST API](https://www.ncbi.nlm.nih.gov/datasets/docs/v2/api/rest-api/) · [使用政策](https://www.ncbi.nlm.nih.gov/home/about/policies/) |
| Europe PMC | 凭已登记保藏号检索书目候选，保留返回的 PMID、DOI 与标题。全文使用遵循逐篇许可。 [REST API](https://europepmc.org/RestfulWebService) |

联调使用 `MICRO_SCIENCE_ONLINE=true`。Provider 固定官方来源，按站点串行限速，缓存近期成功响应，限制响应大小并记录超时和重试终态。当前菌株流程基于已审样本选择查询对象，候选经过人工复核才能形成下一版正式数据。

BacDive 物种与保藏号的首屏接口也独立收到 HTTP 200，分别返回 15 条和 1 条发现记录。该类索引响应为数字 ID 数组，第一页省略 `page`，下一页按官方零基页码请求。 [BacDive 分页示例](https://api.bacdive.dsmz.de/v2/example/taxon/Bacillus)

项目私有 CSV、TSV、JSON 使用业务库内的项目数据集入口。解析、质量统计、版本和原始文件都留在该项目。 [项目空间](PROJECT_WORKSPACE.md)
