# MicroSynDesign 开发路线图

更新于 2026 年 12 月 2 日。本文以当前工作区代码和可重复测试为准。架构和维护指南见 [技术文档](TECHNICAL_DOCUMENTATION.md)。

## 已完成

| 阶段 | 产物 | 验收证据 |
| --- | --- | --- |
| 第一阶段 | 本地 Web、SIM 数据、SQLite 历史、SSE 和报告 | 初始提交 `945be6f` |
| 第二阶段 | DeepSeek、Agent/Tool Registry、YAML、基础并行与澄清 | 提交 `a87ea54c304a3603ee2cf93e06eb5e8ccf9b5560` |
| 第三阶段 | 受约束的五条业务路线、证据字段、评分输入与敏感性、历史方案复用、模型回退展示 | 本次架构审查、技术文档和可重复测试 |
| 第三阶段联调 | 真实 DeepSeek、Europe PMC 在线返回 6 条资料、同源 SSE、Markdown 下载 | 完整设计用 8 次模型请求，后续 3 轮各 1 次。任务 `22c8984041cf4c3f940875d7b8bb955b` 评估 240 组候选成员与比例，生成 3 个模拟方案 |
| 第三阶段本地验收 | 23 项 pytest 测试、类型检查、生产构建、Demo 和真实模型 HTTP 演示 | 默认端口已有服务，独立后端 8320、前端 3320。Demo 完成六轮，真实流程完成四轮。13 项业务 API 与 OpenAPI 对照，三张 Mermaid 图通过语法解析 |
| 第四阶段证据与复现 | 四条摘要级固定文献，两套 SIM 参数，离线复算，工作台评分版本和摘要核对入口 | 43 项 pytest 测试、类型检查、生产构建、六轮同源 HTTP Demo。第三阶段三组历史分数复算一致，新任务还复现 240 次搜索。 [基准与复算](EVIDENCE_AND_SCORING_BENCHMARK.md) |
| 第四阶段模型配置 | DeepSeek、OpenAI、Qwen、Ollama 与通用 Chat Completions 网关 | 五种供应商请求与工具调用通过 Mock。真实 DeepSeek 用一次请求完成知识问答，任务 `3ef9e2b04810495b9d188b776e8be6bb` |
| 第五阶段运行时与工作台 | 项目与消息、v1 备份迁移、Agent 和工具尝试、断线续接、单机检查点续跑及三栏对话 | 真实浏览器设计收到 8 次 DeepSeek 响应，刷新后可继续比较三套模拟方案。 [架构与验收](PHASE_5_ARCHITECTURE.md) · [数据库 ER 与恢复](DATABASE_SCHEMA.md) |
| 对话与人数调整 | 按实际候选库设计或修改人数，旧澄清可续办，在线模型可直接聊天并承接近期消息 | 实际 DeepSeek 生成三套五成员方案，并结合该结果回答写作追问。离线复算核对 126 次搜索，浏览器验证五成员、超额提醒、刷新和改为六成员。 [技术说明](TECHNICAL_DOCUMENTATION.md) |
| 长提示词验收 | 提供可复用的设计委托，校验末段排除条件并复算两次结果 | 1,363 字设计分别经本地回退和模型调度完成，各评估 21 套权重。1,497 字写作追问经模型直接答复。[示例](../data/demo/soil-five-member-prompt.zh-CN.txt) · [实测记录](TECHNICAL_DOCUMENTATION.md#长提示词实测) |

## 进行中

| 工作 | 现状 | 可检查的下一步 |
| --- | --- | --- |
| 文献审阅 | 固定书目有摘要级核对，在线检索包含分类依据及降级原因 | 记录人工全文审阅的结论、对应对象与适用范围 |
| 可复现基准 | 已通过多版本历史报告对照，归档配置、数据与搜索范围 | 将配置快照和计算实现一同做发布版本归档，为将来变更评分公式建立兼容策略 |
| 供应商验证 | DeepSeek 已联调，其余供应商经 Mock 验证 | 取得目标模型配置后，用最小真实任务确认流式 JSON 与工具调用 |
| 运行数据利用 | 已记录尝试、并行区间、取消、断线续接和进程重启 | 用测试样例评估长会话查询成本与单次请求成本归因 |
| 长需求解析 | 同一委托曾触发一次结构化校验回退，换新会话复测通过 | 用受控的无效结构化响应复现回退，核对人数、末段排除项与报告，并记录触发校验的字段类别 |

## 计划

1. 建立真实档案的许可、出处和质量规范，按明确范围审核外部数据。
2. 定义 GSMM、FBA 和模型输入输出的可追溯契约，先在非生物样例与公开教学基准验证。
3. 维护可审阅的实验数据格式，区分观测、推断和缺失值。
4. 建立传统机器学习基准，明确拆分与不确定性。比较有证据支撑的深度学习或 GNN。
5. 在合成基准评估多目标搜索、贝叶斯优化及主动学习接口。
6. 完善 AI4S Agent 的人工审核、结果版本、DBTL 记录与实验反馈管理。

下一阶段先完善 Literature Agent 的全文审阅记录、适用对象和出处，再扩展可回放测试，核验引用能否追溯到对应任务及运行。评分版本继续使用归档基准比对。

## 第三阶段变更清单

- 调度与模型：`backend/workflow.py`、`backend/schemas.py`、`backend/agents.yaml`、`backend/agents/runner.py`、`backend/llm/client.py`、`backend/config.py`、`backend/demo_intent.yaml`。
- 专业工具：`backend/tools/intent.py`、`backend/tools/knowledge.py`、`backend/tools/computation.py`、`backend/tools/registry.py`、`backend/tools/report.py`。
- API 与事件：`backend/main.py`、`backend/store.py`、`backend/events.py`。
- 工作台：`frontend/app/page.tsx`、`frontend/components/design.tsx`、`frontend/hooks/use-session.ts`、`frontend/lib/api.ts`。
- 验收和文档：`tests/test_integrations.py`、`tests/test_workflow.py`、`scripts/demo.py`、`.gitignore`、`README.md`、`docs/PHASE_3_ARCHITECTURE_REVIEW.md`、`docs/TECHNICAL_DOCUMENTATION.md`、`docs/DEVELOPMENT_ROADMAP.md`。
