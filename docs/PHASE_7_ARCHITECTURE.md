# 菌合万象第七阶段

**长期定位**是下一代益生菌与功能型微生物群落智能设计平台。科学底座支持按独立领域数据集扩展，覆盖人类及动物益生菌、植物和农业、食品和工业、环境治理及合成群落。

基线为 `3ba55aa`，开工时本地与实际远端一致，工作区干净。开发前已通过 74 项 pytest 和 6 个 Playwright 场景。第六阶段已经具备科学库、版本化任务文件、SSE 执行记录与文献审核。第七阶段在既有存储和 LangGraph 上扩展真实菌株资料调查、项目数据集、科研资源与成果视图。

| 范围 | 状态 | 本轮交付 |
| --- | --- | --- |
| 通用数据模型与领域扩展 | Implemented | 多来源身份、记录级组装来源、表型及健康获益语境、项目候选审计。正式目录与 SIM 分开运行。 |
| 官方源和首批导入 | Implemented | 16 条农业身份和 4 条既有发酵身份，可按领域、来源和版本筛选。BacDive v2、NCBI Datasets 与 Europe PMC 书目查询使用固定 Provider。 |
| Strain Agent | Implemented | 在已审目录建立可追溯的身份、组装、文献和缺失情况。审核后按固定文件契约交付。 |
| 项目空间与资源中心 | Implemented | 真实工作区文件树、交付区域、私有数据集、在线候选、四个一级入口与旧页面兼容。 |
| 资料广度 | Partial | 当前身份样本覆盖农业和发酵。场景表型、生物安全记录、专用领域导入、自动全文核验和更广评测待补。 |
| 进阶格式和共享 | Partial | 私有数据支持 CSV、TSV、JSON，任务 PDF 提供文本预览。Excel、序列文件和通用共享目录留在后续扩展。 |
| Interaction Agent | Planned | 后续先定义逐条文献观察的菌株归属、研究条件和证据强度接口，以历史固定语料复验。原有 SIM 网络保留独立路线。 |

界面按项目和任务呈现工作文件，明确区分过程与交付。设计参考 Jinwu 的文件树、归属校验与产物面板，以及 EvoScientist 的隔离任务上下文。 [Jinwu 项目布局](https://github.com/zby0407/Jinwu-agent/blob/main/docs/PROJECT_LAYOUT.md) · [Jinwu 工作区安全说明](https://github.com/zby0407/Jinwu-agent/blob/main/docs/guides/sandbox-and-workspace-security.md) · [EvoScientist](https://github.com/EvoScientist/EvoScientist)

## 真实运行

独立验收任务 `e2f2d160b64d48f99fc6455396f92eb4` 使用农业调研原文，审核 16 条身份、1 条组装元数据和 1 篇身份关联文献，保存了 108 次真实工具调用与 4 件交付物。BacDive 详情、NCBI 分类及组装各返回 HTTP 200。Europe PMC 超时，候选获取日志记录失败原因。审核未发现需要返工的已发布资料。固定评测的 6 项检查全部通过。运行记录、任务压缩包和浏览器截图保存在本机 `workspace/phase7-verified-2026-12-03/`。

回归通过 80 项后端测试与 7 个浏览器场景，并完成 TypeScript 检查与 Next.js 生产构建。既有五成员 Simulation 快照离线复算一致，仍为 21 次评估。第七阶段浏览器场景覆盖按领域查询、菌株详情、任务执行、文件树、交付预览、ZIP 下载、刷新和项目数据导入。

[数据来源](SCIENTIFIC_DATA_SOURCES.md) · [Strain Agent](STRAIN_AGENT_SPECIFICATION.md) · [项目空间](PROJECT_WORKSPACE.md) · [交付产物](ARTIFACTS_DESIGN.md)
