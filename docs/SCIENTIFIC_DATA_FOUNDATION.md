# 科学数据目录

## 初始导入

科学库 `science.sqlite3` 独立版本为 1。应用启动时导入 `data/science/` 的已审核样本。浏览器的「科学数据与数据集」可按版本、实体类型与名称查询，并显示来源、许可、获取日期、SHA-256 和导入记录。

| 版本 | 导入结果 | 证据范围 |
| --- | --- | --- |
| `bacdive-food-fermentation-identities@2026-12-03` | 4 条分类身份、4 条菌株身份 | 名称与 DSM、ATCC 对应编号取自核对日期的公开条目。已查到的历史 DOI 作为补充版本线索随记录保存。 [BacDive 条款](https://bacdive.dsmz.de/about) · [公开档案示例](https://bacdive.dsmz.de/strain/6629) |
| `community-methods-literature@2026-12-03` | 4 条文献、5 条证据 | 4 条摘要级证据与 1 条经公开全文图注核对的记录。后者只描述图 1b、1d 所展示的方法和示例。 [MIMIC 原文](https://academic.oup.com/bioinformatics/article/41/5/btaf174/8142424) |

随库 JSON 是人工提取及核查后的来源字段快照，附了原始来源链接与转写说明。校验值覆盖随库快照原始字节，导入后可与入库记录逐项对照。书目记录保存事实元数据与团队撰写的注释，原文版权依出版方条款。菌株样本仅含身份元数据，表型证据实体需关联文献与菌株；首批表型证据为 0 条。

## 来源调研

- BacDive 当前提供免注册的 v2 接口，v1 固定在 2025 年 4 月的内容。初始样本通过公开条目页面核对。DSMZ 公布 CC BY 4.0 与数据使用条件。 [BacDive API](https://api.bacdive.dsmz.de/) · [许可与引用](https://bacdive.dsmz.de/about)
- NCBI Taxonomy 提供标准分类名称、TaxID 和可下载的分类数据库。首批所列保藏编号来自 BacDive，其分类命名与未来引入的 TaxID 映射应分开登记。 [NCBI Taxonomy](https://www.ncbi.nlm.nih.gov/datasets/taxonomy/) · [NCBI 数据使用政策](https://www.ncbi.nlm.nih.gov/home/about/policies/)
- Europe PMC 搜索用于发现文献候选，查阅与再分发全文时应核对单篇权利。研究报告采用已审核证据集，候选的来源、查询和异常保存在任务。 [Europe PMC REST](https://dev.europepmc.org/RestfulWebService) · [开放文献访问范围](https://dev.europepmc.org/developers)
- 后续开放观测数据及论文补充材料需逐个核查版本、许可、观测单位和研究条件。首批数据覆盖身份和文献证据。

## 导入和隔离

~~~powershell
uv run --locked python -m scripts.import_science data/science/bacdive-identities.json --workspace workspace/science-check
~~~

导入器核对实体字段、引用完整性、重复标识、许可和版本。逐字节相同的版本登记 duplicate，冲突则拒绝并留存失败记录。有明确缺失的可选字段存为 null。新版本保留各自的来源快照、时间、校验值和清洗说明。SIM 评分器仍只读取 `Strain` 与现有 SIM 目录。旧任务继续使用自己的评分和候选快照复算。 [数据契约](../backend/scientific_data.py) · [历史复算](EVIDENCE_AND_SCORING_BENCHMARK.md)
