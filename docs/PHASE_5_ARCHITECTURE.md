# 第五阶段架构审查与实现

## 开发前检查

2026-12-02 获取远端 main 后，本地与远端均为 `a9a1d23b1aae7f5dd0cce8b4414a34bb16684db6`，双向差异为零，工作区干净。Windows 基线通过 43 项 pytest、前端类型检查与 Next.js 生产构建。

| 检查对象 | 已有能力 | 本阶段要解决的问题 |
| --- | --- | --- |
| 业务 SQLite | sessions、tasks、events，运行中会话唯一索引，报告快照 | 缺少版本、项目、消息和运行实体。任务读写跨事务，终态可能与迟到事件冲突 |
| LangGraph | 独立 checkpoints 和 writes，按任务作为 thread；主控校验五种科研路径 | 启动时统一将 running 标为失败，未消费已有检查点 |
| Agent 与工具 | YAML 白名单、结构化决策、真实并行、确定性 SIM 评分 | 每次调用缺少独立 ID、耗时和摘要，节点在 SSE 之外难以追踪 |
| WebUI | 历史任务、Markdown、网络与报告，支持 EventSource | 首页为总览，对话从任务拼接。刷新或断线时缺少与消息一致的游标，检查器无法区分运行尝试 |

金乌本地版本 `dfc24f7` 的 RuntimeThread、RuntimeTurn、RuntimeItem 与 WebUI 将运行和界面关联。EvoScientist 的 SubAgent 工厂、项目级上下文和多界面共用后端提供了职责划分参考。此处沿用本项目的 FastAPI、SQLite、HTTPX 与 LangGraph，自行实现会话、消息、运行摘要和恢复机制。[Jinwu-agent](https://github.com/zby0407/Jinwu-agent) · [EvoScientist](https://github.com/EvoScientist/EvoScientist)

实施顺序为版本化存储与历史迁移、事件及可恢复执行、对话工作台、浏览器与实际工作流验收。保留独立评分基准、审核门槛、模拟标识和既有业务路由。

## 第五阶段的运行架构

```mermaid
flowchart LR
    U["研究人员"] --> UI["项目及会话 / 对话 / 执行检查器"]
    UI -->|REST| A["FastAPI"]
    A --> B["Store 业务数据库"]
    A --> W["ExecutionService 单机执行器"]
    W --> M["LangGraph Master"]
    M --> S["已校验计划与专业节点"]
    S --> T["YAML 权限与 Python 工具"]
    S --> L["服务端模型适配"]
    T --> K["SIM 档案、欧洲 PMC 与版本化评分"]
    S --> R["Review 与报告"]
    S --> C["独立 SQLite 检查点"]
    R --> B
    B -->|SSE 和一致快照| UI
```

左栏的项目限定历史会话与报告。中栏显示独立保存的请求、答复、澄清和笔记，并可选中历史消息继续研究。右栏读取真实运行尝试，可展开工具参数、结果、耗时、失败和来源。主入口显示对话，科研总览和原有资源视图仍可从导航进入。

## Agent 执行和恢复

```mermaid
flowchart TD
    Start([提交或恢复]) --> Check{有可用检查点}
    Check -->|首次运行| M["Master 解析与计划校验"]
    Check -->|已保存图状态| Resume["继续未完成的节点或发布已有结果"]
    Resume --> Finish["业务库终态事务"]
    M -->|须补充| Clarify["记录澄清问题"]
    Clarify --> Finish
    M -->|新建| L["Literature"]
    M -->|新建| S["Strain"]
    L --> I["Interaction"]
    S --> I
    M -->|替代方案且可复用文献| S2["Strain 与已有证据"]
    S2 --> I
    I --> P["Prediction 确定性评分"]
    P --> O["Optimization 枚举"]
    O --> R["Review"]
    M -->|解释| H["读历史方案"]
    H --> R
    M -->|指定移除| D["移除对照计算"]
    D --> R
    M -->|概念问答| K["知识答复所需证据"]
    K --> R
    R --> Finish
```

后端把模型建议限制在已注册的角色和工具内。实际调度仍由 `ExecutionPlan` 与 LangGraph 条件边决定。专业节点共享 `traced` 入口，每次调用产生 run_id；`AgentRun.invoke` 校验工具权限和参数，为实际执行分配 call_id。同一节点缓存已完成的同参数工具结果。节点输入、输出、选用证据 ID 用摘要登记，任务产物保留科学输入与校验结果。

任务的可恢复请求与用户消息同事务创建，持有工作区锁的服务才启动执行器。图通过 `durability="sync"` 和任务专属 thread 写入检查点。重启时关闭遗留的运行尝试，保留已完成记录；已有节点结果可复用。上次恰好完成图但还未发布事务时直接发布保存的结果。尚未开始图的任务使用其原始启动参数。取消是显式终态；配置不匹配或无法恢复时写入可见原因。一个未完成的远端工具或模型调用在断电后可能重试，外部供应商的逐次扣费不具有事务保证。

## SSE 事件链

```mermaid
sequenceDiagram
    participant G as Agent 或工具
    participant B as 业务 SQLite
    participant A as FastAPI
    participant C as 浏览器
    G->>B: 写入事件及尝试、消息投影
    B-->>A: 事务提交后的事件 ID
    C->>A: GET runtime
    A-->>C: Task、消息、运行、产物和同事务游标
    C->>A: GET events?after=cursor
    A-->>C: 按 ID 发送已提交事件
    C->>A: 重连带 Last-Event-ID
    A-->>C: 回放较大游标以后的事件
    G->>B: 终态、最后消息、资源和产物同事务提交
    A-->>C: terminal
    C->>A: 读取最终快照或断流回退快照
```

当前浏览器即时追加 `message_delta`，对结构性变化合并读取快照。浏览器和服务器均处理重复送达。事件连接中断时会显示提示并轮询快照；页面重新载入从已提交消息和游标开始。模型供应商内部的流式 JSON 和 Function Calling 与用户可见的答复段落各有独立用途。

## 前后端数据交互

```mermaid
sequenceDiagram
    actor U as 用户
    participant F as 工作台
    participant A as API 与 Store
    participant W as 执行器
    U->>F: 新建项目和会话
    F->>A: POST projects、sessions
    U->>F: 研究需求或追问选定历史方案
    F->>A: POST session tasks，附来源与焦点
    A-->>F: 202 及 task_id
    A->>W: 调度已持久化的请求
    F->>A: 读会话、任务快照及 SSE
    W->>A: 保存运行、工具、审核与产物
    F->>A: 打开产物或下载 Markdown
    U->>F: 刷新或切换历史会话
    F->>A: 按保存的项目、会话、任务 ID 读取
    A-->>F: 同一版结果、运行记录及证据
```

## Windows 验收记录

| 验收层 | 实际结果 |
| --- | --- |
| 自动化与文档 | Windows、Python 3.12.13、Node.js 24.14.0。50 项 pytest 与 4 个 Playwright 场景通过，前端类型检查和正式构建通过。浏览器实测渲染了技术文档内 8 张 Mermaid 图 |
| 业务迁移 | 真实旧库副本 5 个会话、10 个任务，旧事件 ID 和正文逐条一致。详见数据库文档 |
| 恢复边界 | 新任务尚未进入图、并行检索过程中重启、工作进程异常退出、最终图已保存但正式事务未提交、配置不匹配分别有测试 |
| 浏览器 | Playwright 用 Edge 打开真实 Next.js 与临时 FastAPI。四个场景覆盖创建项目、会话与笔记、连续追问、实时双分支与答复段落、刷新、取消、报告、断流轮询及窄屏错误恢复。测试夹具只为观察短暂状态延长局部调用耗时 |
| 无密钥 HTTP 演示 | 正式构建的同源代理完成 6 轮。13 条消息含笔记，首项设计 7 个节点、8 个产物、240 次模拟评估和 3 个方案 |
| 真实浏览器与 DeepSeek | 生产构建从界面提交任务 `509425ec6371469ab92462ffe3ec810f`。收到 8 次模型响应，5 个角色实际调用模型，工具共执行 8 次。模型回退 0 次。SQLite 中 7 条运行、67 条含兼容别名的事件、2 条消息、8 个产物。文献与菌株执行区间重叠约 0.984 秒 |
| 在线文献 | 此次 Europe PMC 超时，返回 4 条已归档的方法书目，保留 `retrieval=fallback` 和 `retrieval_issue=timeout`。结果保持 Simulation |
| 核对与截图 | 浏览器刷新恢复，页面分数与 API 一致，下载正文与数据库归档一致。截图在 `workspace/phase5-preview/deepseek/workbench.png` 和同目录的 `network.png`；Demo 另存至 `demo/` |

联调工作区共记录到 17 次真实模型响应。调试阶段的一次 PowerShell 管道将中文替换为问号，触发 1 次知识问答。修正编码后的后端设计和表中的正式浏览器设计各收到 8 次响应。模型响应计数来自已收到响应的进度事件，未进行逐任务 token 或账单核算。

## 后续维护

### 本轮代码入口

| 变更 | 主要文件 |
| --- | --- |
| 数据层与迁移 | `backend/database_schema.sql`、`database.py`、`store.py`、`resources.py`、`run_records.py`、`scripts/workspace_db.py` |
| 工作流与 HTTP | `backend/main.py`、`workbench_api.py`、`runtime_models.py`、`execution.py`、`events.py`、`trace.py`、`workflow.py`、`agents/runner.py` |
| 三栏页面 | `frontend/app/page.tsx`、`layout.tsx`、`workbench.css`、`components/design.tsx`、`project-switcher.tsx`、`run-inspector.tsx`、`research-results.tsx`、`markdown.tsx` |
| 前端数据层 | `frontend/hooks/use-session.ts`、`use-runtime.ts`、`frontend/lib/api.ts` |
| 验收与依赖 | `tests/test_persistent_runtime.py`、`tests/ui_fixture.py`、`frontend/playwright.config.ts`、`frontend/e2e/workbench.spec.ts`、`frontend/scripts/browser-demo.mjs`、`scripts/demo.py`、Python 与 npm 清单和锁文件 |
| 文档 | README、第三方声明、技术文档、开发路线、数据库说明和本架构审查 |

FastAPI OpenAPI 中有 23 项业务操作。本轮新增 10 项，涵盖项目列表和详情、创建项目、会话改名、读写消息、查询运行和一致快照、列举及读取产物。原有任务、SSE 和 Markdown 下载路径保留。参数和错误状态见 [技术文档第十一章](TECHNICAL_DOCUMENTATION.md#第十一章-api-接口)。

### 增加专业节点

新增 Agent 时，分别更新 YAML、输出 Schema、白名单、计划校验和图节点。将公开输入输出摘要添加到 `backend/trace.py`，将可归档结果登记到 `backend/resources.py`。在恢复、取消及审核失败路径断言实际运行及产物，再检查 UI 如何显示新类型。历史记录中拿不到的时间和来源保持空值。下一轮优先补充 Literature Agent 的全文级人工核验记录、证据适用范围和可回放测试样例。

[数据库 ER 图与迁移命令](DATABASE_SCHEMA.md) · [技术文档](TECHNICAL_DOCUMENTATION.md) · [开发路线图](DEVELOPMENT_ROADMAP.md)
