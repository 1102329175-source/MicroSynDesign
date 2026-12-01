# MicroSynDesign 开发路线图

更新于 2026 年 12 月 1 日。本文以当前工作区代码和可重复测试为准。架构和维护指南见 [技术文档](TECHNICAL_DOCUMENTATION.md)。

## 已完成

| 阶段 | 产物 | 验收证据 |
| --- | --- | --- |
| 第一阶段 | 本地 Web、SIM 数据、SQLite 历史、SSE 和报告 | 初始提交 `945be6f` |
| 第二阶段 | DeepSeek、Agent/Tool Registry、YAML、基础并行与澄清 | 提交 `a87ea54c304a3603ee2cf93e06eb5e8ccf9b5560` |
| 第三阶段 | 受约束的五条业务路线、证据字段、评分输入与敏感性、历史方案复用、模型回退展示 | 本次架构审查、技术文档和可重复测试 |
| 第三阶段联调 | 真实 DeepSeek、Europe PMC 在线返回 6 条资料、同源 SSE、Markdown 下载 | 完整设计用 8 次模型请求，后续 3 轮各 1 次。任务 `22c8984041cf4c3f940875d7b8bb955b` 评估 240 组候选成员与比例，生成 3 个模拟方案 |
| 第三阶段本地验收 | 23 项 pytest 测试、类型检查、生产构建、Demo 和真实模型 HTTP 演示 | 默认端口已有服务，独立后端 8320、前端 3320。Demo 完成六轮，真实流程完成四轮。13 项业务 API 与 OpenAPI 对照，三张 Mermaid 图通过语法解析 |

## 进行中

| 工作 | 现状 | 可检查的下一步 |
| --- | --- | --- |
| 文献可用性与证据审阅 | 当次在线成功，代码能区分降级原因，包含摘要级标签 | 整理跨网络可用性测试，增加全文评价状态的人工记录 |
| 可复现基准 | 配置、逐案输入、历史及偏好对比已保存 | 增加多版本历史报告的对照用例和版本归档 |
| 工具可靠性 | 流式协议检查、权限、证据拦截和回退齐备 | 汇总回退率、SSE 恢复与预算测试，形成可复用的维护检查 |

## 计划

1. 建立真实档案的许可、出处和质量规范，按明确范围审核外部数据。
2. 定义 GSMM、FBA 和模型输入输出的可追溯契约，先在非生物样例与公开教学基准验证。
3. 维护可审阅的实验数据格式，区分观测、推断和缺失值。
4. 建立传统机器学习基准，明确拆分与不确定性。比较有证据支撑的深度学习或 GNN。
5. 在合成基准评估多目标搜索、贝叶斯优化及主动学习接口。
6. 完善 AI4S Agent 的人工审核、结果版本、DBTL 记录与实验反馈管理。

下一阶段建议优先补齐**证据与评分版本的回归基准**。验收件是已核对出处的固定非敏感文献集、至少两套可复算的 SIM 评分配置和历史报告对照。

## 第三阶段变更清单

- 调度与模型：`backend/workflow.py`、`backend/schemas.py`、`backend/agents.yaml`、`backend/agents/runner.py`、`backend/llm/client.py`、`backend/config.py`、`backend/demo_intent.yaml`。
- 专业工具：`backend/tools/intent.py`、`backend/tools/knowledge.py`、`backend/tools/computation.py`、`backend/tools/registry.py`、`backend/tools/report.py`。
- API 与事件：`backend/main.py`、`backend/store.py`、`backend/events.py`。
- 工作台：`frontend/app/page.tsx`、`frontend/components/design.tsx`、`frontend/hooks/use-session.ts`、`frontend/lib/api.ts`。
- 验收和文档：`tests/test_integrations.py`、`tests/test_workflow.py`、`scripts/demo.py`、`.gitignore`、`README.md`、`docs/PHASE_3_ARCHITECTURE_REVIEW.md`、`docs/TECHNICAL_DOCUMENTATION.md`、`docs/DEVELOPMENT_ROADMAP.md`。
