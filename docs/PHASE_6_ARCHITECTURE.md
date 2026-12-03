# 第六阶段科学数据与研究运行

本页保留第六阶段的交付与验收原貌。菌株调查、领域数据兼容、项目工作区扩展和当前版本见 [第七阶段架构](PHASE_7_ARCHITECTURE.md)。

开发基线为 `2c59840`。本地与远端 main 在开工时一致。基线 66 项 pytest 通过。逐项复核确认了 10 条 SIM 档案、4 条固定书目、模拟专用数据库约束和 Schema、静态候选筛选、固定节点、末端 Review、9 项工具与 3 项模型可见工具、缺少 Skill 注册表和科研文件目录，以及每任务每类型仅一项产物的限制。

参考 Jinwu 的专业 Agent 工具白名单、任务归属与审核发布机制，也参考 EvoScientist 的会话工作区和可重复评测。当前实现沿用项目已有 Agent、Tool Registry、SSE 和任务身份。 [Jinwu-agent](https://github.com/zby0407/Jinwu-agent) · [EvoScientist](https://github.com/EvoScientist/EvoScientist) · [Agent Skills 规范](https://agentskills.io/specification)

| 优先级 | 状态 | 已验证范围 |
| --- | --- | --- |
| A 科学数据 | Implemented | 独立科学库、17 条审核数据、版本与许可、幂等导入、来源浏览。 [科学目录](SCIENTIFIC_DATA_FOUNDATION.md) |
| B 科研文件 | Implemented | 任务目录、版本、哈希、工具产物、文件预览和导出。 [文件工作区](RESEARCH_WORKSPACE.md) |
| C 工具 | Implemented | 复用 `search_literature`，新增 15 项研究工具。研究工具由指定工作流调用，逐次保存实际执行信息。 |
| D Skills 与方法 | Partial | 2 项内置 Skill，文本清单导入、授权声明、确认及启停，2 项科研方法登记。目录包、扩展素材及模型按需调度待开发。 |
| E Literature Agent | Partial | 固定公开方法语料库、可选 Europe PMC 候选检索、证据表、全文定位记录、审核及一次有界修订。研究计划和工具选择由确定性配置执行。全文自动获取和开放域选题待开发。 |
| F 评测 | Partial | 一个独立可复查语料基准，覆盖 7 项检查。训练导出先保留未审标签状态。后续扩充独立任务、人工评价和模型版本对照。 |

## 工具、Skills 和方法

| 用途 | 工具 |
| --- | --- |
| 文献 | `search_literature`、`get_publication_metadata`、`read_literature`、`validate_citation` |
| 数据 | `query_scientific_database`、`list_datasets`、`inspect_dataset`、`validate_dataset` |
| 文件 | `list_files`、`read_text`、`read_pdf`、`read_table`、`write_file`、`create_artifact` |
| 统计 | `summarize_table`、`plot_chart` |

`AgentRun.invoke` 校验工具作用域、Agent 白名单、参数与结果，记录开始、完成、失败和调用归属。写入正文从公开跟踪摘要中省略。PDF 读取走固定解析器子进程和有限页数。自定义代码执行留在规划阶段。

文献任务登记使用的 `literature-review@1.0` 和 `citation-verification@1.0`。用户可以导入带 YAML front matter 的独立 SKILL.md，查看声明并确认启用。导入内容作为文本管理，工具授权为零，内置工作流读取自身配置并核对现有白名单。 [Skill 注册](../backend/research_skills.py)

`frequency-counts@1.0` 以证据行为计数单位，记录缺失值，验收中核对出 4 条摘要级和 1 条全文定位证据。`snapshot-integrity@1.0` 校验 SHA-256 及解析后的记录。SIM 继续由独立的评分快照和复算基准管理。 [R 类别计数](https://stat.ethz.ch/R-manual/R-devel/library/base/html/table.html) · [NIST 安全哈希标准](https://csrc.nist.gov/pubs/fips/180-4/upd1/final) · [方法定义](../backend/research_methods.py)

## 研究计划演进

现有固定研究路线为 Master → Literature → Reviewer。Master 从显式任务类型确定范围。Literature 先建立摘要筛选表，Reviewer 核对数据与引文后补入已有的全文核验记录，基于最终证据表生成统计和图表，再发布报告。任一身份、表格或来源审核失败会终止发布。

下一版把计划拆成带 `step_id`、`agent`、`objective`、`dependencies`、`expected_inputs`、`expected_outputs`、`acceptance_criteria`、`allowed_tools`、`available_skills`、`status`、`revision` 和 `budget` 的可验证步骤。执行器根据依赖并行推进并保存计划版本；审核分别登记计划、数据、方法、证据和结果，问题单引用具体步骤和产物。局部修订设次数、工具调用额度和停止条件。最终发布仍由服务端按检查结果执行。

## 运行与评测记录

独立工作区 `workspace/phase6-verified-2026-12-03` 的任务 `eab1b3970dd14aa98be3c80e4dc8858b` 使用评测原文，保存了 31 次真实 ToolCall 和 6 个研究文件。启用 Europe PMC 的本机请求超时，运行记录保存 `fallback/timeout` 并使用已核验的固定资料。审核执行 1 次修订，核对 4 篇论文的 DOI 与 PMID。压缩包包含证据表、图表、审核 JSON、主报告和清单。

~~~powershell
uv run --locked python -m scripts.evaluate_literature eab1b3970dd14aa98be3c80e4dc8858b --workspace workspace/phase6-verified-2026-12-03
~~~

首批验收得 7/7，评估档案记录任务输入、源版本、工具、Skill 版本、执行轨迹、产物、失败项和人工复核状态。该归档可复查固定语料流程，训练许可字段为 false。 [评测规则](../evaluation/literature/community-methods.json) · [运行评测工具](../scripts/evaluate_literature.py)

后端验收通过 74 项 pytest。浏览器覆盖科学目录、文献调研、执行检查器、文件预览、上传、下载和刷新，以及既有 Simulation 场景。TypeScript 检查和 Next.js 生产构建通过。历史五成员 SIM 任务离线复算仍为 21 次评估且结果一致。科学目录和科研文件截图分别以 `phase6-science.png` 和 `phase6-research.png` 保存于本机验收目录。
