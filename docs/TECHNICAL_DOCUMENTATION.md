# 菌合万象（MicroSynDesign）技术文档

- **适用版本** 第七阶段开发版，FastAPI 应用版本 0.7.0，业务数据库版本 3，独立科学数据库版本 2
- **核对日期** 2026 年 12 月 2 日
- **维护范围** 本地工作台、Agent 调度、SIM 计算、证据审核与任务记录

本指南面向开发人员、数学与生命科学方向的科研人员、项目交接成员及技术答辩人员。章节中的 **Implemented** 表示代码已接入，**Partial** 表示实现范围或外部联调有明确限制，**Planned** 表示后续工作。

## 第一章 项目概述

菌合万象面向益生菌与功能型微生物群落研究。第七阶段通过领域数据集支持资料的研究语境管理，统一呈现真实来源和项目文件。现实菌株身份调研、真实方法文献调研与 Simulation 各有明确入口。 [第七阶段实现与验收](PHASE_7_ARCHITECTURE.md)

项目英文名称为 **MicroSynDesign**。它是用于功能型微生物群落理论设计、科研流程展示和竞赛技术答辩的 AI4S 软件原型。用户可以提出一个模拟设计目标，查看 Agent 工具记录和可追溯报告，也可以解释已有方案、比较指定成员的移除效果、搜索替代模拟组合或询问概念。

当前阶段运行 **Simulation**。内置 SIM 档案、抽象接口、相对权重和数值评价用于验证工作流及比较规则。公开文献提供背景及带出处的摘要记录，实验观察的适用范围限原研究对象。部署面向单机开发与展示。真实档案治理、代谢模型与实验数据接入属于 **Planned**，须逐项明确适用范围、来源和验收依据。

## 第二章 总体技术架构

```mermaid
flowchart LR
  U["用户"] --> F["Next.js 工作台"]
  F -->|"同源 HTTP 与 SSE"| A["FastAPI"]
  A --> M["LangGraph Master Agent"]
  M --> S["专业 Agent 与确定性节点"]
  M --> L["Chat Completions 供应商适配"]
  S --> L
  S --> P["Tool Registry 与 Python 工具"]
  P --> D["SIM 档案与本地书目"]
  P --> E["Europe PMC"]
  P --> R["Review 与 Markdown 报告"]
  A --> Q["SQLite 项目、会话、消息、任务、运行、产物及事件"]
  M --> C["SQLite Checkpointer"]
  R --> Q
  R --> W["工作区报告文件"]
  Q --> F
```

| 层 | 实际实现 |
| --- | --- |
| 前端 | Next.js App Router 的单页工作台，React 管理视图、会话与选择，Cytoscape.js 绘制网络 |
| API | FastAPI 生命周期持有工作区锁、模型 HTTP client、LangGraph Checkpointer 与 ExecutionService。业务库登记可恢复任务 |
| Agent | YAML 定义职责与权限，Master 将模型建议编译为类型化计划，LangGraph 执行既有节点 |
| 模型 | 服务器通过 HTTPX 连接 OpenAI 兼容 Chat Completions 接口 |
| 数据 | SIM 与书目 JSON 随项目分发，业务 SQLite 持久化项目、会话、消息、任务、运行记录、资源和产物，独立检查点库保存图状态 |
| 科学计算 | Python 枚举、模拟边匹配、评分和审核，配置经过 Pydantic 校验 |
| 通信 | Next.js 将 `/api/*` 重写到后端，EventSource 按持久化游标订阅 SSE，终态和断线回读一致运行快照 |

## 第三章 技术栈及选型依据

| 技术 | 状态与项目职责 |
| --- | --- |
| Next.js 16.4.6 | Implemented。提供 App Router、开发服务器、生产构建与 API rewrite |
| React 19.3.1 | Implemented。工作台组件、事件订阅生命周期、当前会话与方案状态 |
| TypeScript 5.9.3 | Implemented。记录前端数据契约、图元素类型与构建检查 |
| Tailwind CSS | 当前使用 `globals.css` 管理响应式布局和视觉样式，Tailwind CSS 未纳入构建 |
| Cytoscape.js 3.35.0 | Implemented。将结构化成员和互作转成可交互网络 |
| Python 3.12.13 | Implemented。锁定的本机验证环境。项目声明 Python 3.11 或更新版本 |
| FastAPI 0.165.0 | Implemented。输入校验、错误分支、SSE、报告下载及 OpenAPI |
| LangGraph 1.2.24 | Implemented。StateGraph、条件分流、并行汇合及进程间可读取的检查点 |
| LangChain | `langchain-core` 1.8.5 作为传递依赖。应用的模型通信由 HTTPX 实现 |
| DeepSeek 与兼容供应商 | Implemented。默认使用非思考模式的 `deepseek-flash`，独立配置可切换到 OpenAI、Qwen、Ollama 或兼容网关。后四种已做 Mock 协议测试 |
| Pydantic 2.14.4 | Implemented。请求、计划、科学产物、工具参数和模型输出校验 |
| SQLite 3.53.1 | Implemented。本机 Python 链接版本。两个数据库分别持久化业务与图状态 |
| Europe PMC | Partial。主题检索和摘要解析已接入，在线可用性取决于网络，失败时带原因回退 |
| NumPy、Pandas、Scikit-learn | 当前评分与枚举使用 Python 标准库，这三项未纳入实现 |

数学公式经 remark-math、rehype-katex 和 KaTeX 渲染。Playwright Test 启动隔离的服务与真实浏览器做回归。

精确依赖以 `uv.lock` 和 `frontend/package-lock.json` 为准。表中的版本为本机核对值。

## 第四章 项目目录结构

```text
backend/
  main.py                   FastAPI、生命周期、事件流与下载
  workbench_api.py          项目、消息、运行快照与产物 API
  runtime_models.py         工作台对象的 Pydantic 契约
  execution.py              后台执行、取消、检查点恢复与结果发布
  database.py               工作区锁、SQLite 备份与迁移
  database_schema.sql       表、约束、索引与群落视图
  run_records.py, trace.py  节点及工具尝试的投影和公开摘要
  resources.py              跨任务资源与产物登记
  config.py                 配置优先级、模型与在线检索模式
  schemas.py                Pydantic 数据契约
  workflow.py               DesignState、节点和路由
  agents.yaml               Agent 提示词、工具与输出绑定
  demo_intent.yaml           Demo 识别词表
  agents/registry.py        YAML 加载和 Schema 关联
  agents/runner.py          模型会话、参数校验、单节点工具执行
  llm/client.py             Chat Completions、流式分段和错误映射
  tools/registry.py         ToolSpec、模型可见性和上下文适配
  tools/intent.py           规则解析、约束核对、执行计划
  tools/knowledge.py        SIM 档案、书目、Europe PMC、概念答复
  tools/computation.py      模拟互作、评分输入、敏感性、组合枚举
  tools/report.py           证据审核和 Markdown
  simulation.py            评分配置校验
  simulation.yaml          版本、评分系数、偏好和网格
  events.py, store.py       事件 Schema 与 SQLite
frontend/
  app/page.tsx              导航、工作区视图与历史任务联动
  app/layout.tsx            页面元数据与全局样式入口
  app/globals.css           样式和断点
  components/               总览、对话、工具记录与网络
  app/workbench.css         三栏布局、运行详情、科研结果与移动端断点
  hooks/use-session.ts      读取会话与消息、提交需求和笔记、取消任务
  hooks/use-runtime.ts      快照游标、EventSource、合并读取和断线回退
  e2e/workbench.spec.ts     Edge / Chromium 交互回归
  scripts/browser-demo.mjs  正式服务的浏览器端到端验收和截图
  lib/api.ts                数据类型和 fetch 适配
  next.config.ts            API 同源 rewrite
data/
  demo/strains.json         虚构 SIM 档案
  knowledge/bibliography.json 本地公开方法书目
tests/                      pytest 与 HTTPX Mock
scripts/
  start.ps1                 Windows 依赖安装和服务启动
  workspace_db.py           工作区备份与恢复到新目录
  demo.py                   同源 HTTP 验收和最小真实模型联调
  replay_scoring.py         只读复算历史评分与已记录的组合搜索
docs/                       技术文档、路线图与架构审查
workspace/                  运行产生的数据库、报告和日志
```

`workspace/` 在实际运行时创建或由 `MICRO_WORKSPACE` 指向独立工作区。根目录还包含 `.env.example`、`.python-version`、`pyproject.toml`、README 和第三方声明。内部实施计划、参考资料与运行产物由 `.gitignore` 排除。

## 第五章 LLM 模型接入

真实模型配置示例，凭证由本地环境注入。

```dotenv
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=
LLM_TIMEOUT_SECONDS=45
MICRO_LITERATURE_ONLINE=
MICRO_WORKSPACE=workspace
MICRO_SCORING_PROFILE=simulation-v1
```

操作系统环境覆盖根目录 `.env`。`backend/llm/providers.py` 定义模型地址、输出上限字段及供应商选项。DeepSeek 优先读取 `DEEPSEEK_*`，兼容已有 `LLM_*`。显式选择 OpenAI、Qwen 或 Ollama 时使用独立配置。通用兼容网关显式配置 `LLM_*`。原有仅使用 `OPENAI_*` 的配置仍可自动进入兼容模式。具体变量见 [README](../README.md#可选配置)。

设置 `LLM_PROVIDER=demo` 或缺少有效模型配置时使用 Demo。配置变更在后端重启时生效。兼容端点地址须使用 HTTPS 或本机回环 HTTP，填写 API 基础路径。在线文献开关独立，留空时按模型模式判断。

`LLMClient.complete` 通过 `POST {base_url}/chat/completions` 发送 `model`、`messages`、`stream=true`，输出上限字段默认 `max_tokens=2048`，OpenAI 使用 `max_completion_tokens`。DeepSeek 额外发送 `thinking.type=disabled`，Qwen 可选 `enable_thinking=false`。最终结构化轮次发送 `response_format.type=json_object`，System Prompt 附目标 Pydantic JSON Schema。Function Calling 时，Runner 发送当前 Agent 的可见工具 Schema，下一轮传入 assistant 工具调用消息及逐条带匹配 `tool_call_id` 的 tool 消息。 [DeepSeek Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/) · [OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat/create) · [Qwen OpenAI 兼容接口](https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope) · [Ollama OpenAI 兼容接口](https://docs.ollama.com/api/openai-compatibility)

HTTPX 对远端 SSE 按索引拼接 `delta.tool_calls`，并累计文本片段。兼容端点的非 SSE JSON 也走响应上限与终止状态检查。超时、HTTP 错误、断连、非法 JSON、截断内容、非允许工具、非法参数与输出 Schema 不匹配映射为安全错误。本阶段默认不自动重试，每个 Agent 有有限轮次，工具响应轮次按需执行。模型失败由安全的规则或确定性产物降级，Python 工具或审核失败结束任务。

凭证只进入后端 Authorization 请求头。日志记录任务、Agent、模型、耗时和错误类别。模型调用会向配置的供应商发送用户需求和必要的结构化上下文。模型原始 token、提示词、请求头及推理内容不进入前端消息流。

## 第六章 多智能体系统设计

### 6.1 各 Agent 的契约

以下节点的 System Prompt 和可调用工具均声明在 `backend/agents.yaml`。表中列出的输出 Schema 均由 `backend/agents/registry.py` 关联到 `backend/schemas.py`。

| Agent | 目的、职责和输入 | 工具与输出 | 失败处理和衔接 |
| --- | --- | --- | --- |
| Master | 接收用户原话、近期消息、焦点方案、各场景库存与待处理请求 | 一次 JSON 模型请求输出 `DesignRequest`。设计操作编译为 `ExecutionPlan`，开放对话使用 `chat_reply` 直接答复 | 按排除后的 SIM 候选数校验人数。模型不可用时可继续本地设计和概念问答 |
| Literature | 根据已验证场景选择公共生态主题词，读取资料并排序 | `search_literature` 返回 `LiteratureResult`。模型以 `LiteratureAnnotation` 建议书目下标 | 请求失败选默认关键词，远端检索失败用本地书目和降级原因。向 Review 提供出处 |
| Strain | 根据场景和排除项载入 SIM 档案。输出角色、接口、通路和筛选依据 | `query_strain` 与 `extract_strain_features`。模型输出 `StrainAnnotation`，代码返回 `Candidate` 列表 | 模型注释失败使用档案分类，Python 工具失败结束任务。与 Literature 并行 |
| Interaction | 解释已算出的模拟喂养、互补、竞争和显式拮抗 | `analyze_metabolic_interaction` 返回 `Interaction` 列表，`InteractionAnnotation` 只决定已有关系关注顺序 | 模型注释失败仍使用已有边，计算失败结束。边流向评分、优化和审核 |
| Prediction | 计算等权基准，或对已指定成员做局部移除对照 | `predict_community_function` 产生 `BaselineResult`。移除分支调用 `compare_removal` 产生 `RemovalComparison` | 确定性 Python。候选不足时基准为空，失效的历史方案会在校验中拦截 |
| Optimization | 使用成员数、排除项、偏好与已有组合进行网格搜索 | `optimize_community` 返回 `OptimizationResult` | 确定性 Python。无可行组时返回空方案列表，设计报告保留限制 |
| Review | 对照 SIM 档案、工具边、成员权重、评分输入与文献来源，生成答复 | `review` 返回 `ReviewResult`，完整设计可让模型做一次 `ReviewAnnotation`。设计类使用 `generate_design_report` | 校验失败拦截报告。附加注释失败仍保留确定性审核。知识问答只返回答复 |

### 6.2 注册、权限与运行

Agent Registry 读取 YAML 并校验 Agent 名称、重复项、工具存在性与输出 Schema。Tool Registry 的 `ToolSpec` 绑定描述、Python callable、参数模型、可见性与可选合并策略。Runner 先检查当前 Agent 声明，再检查模型可见性，并用 Pydantic 拒绝非法参数。模型无法提供工作区路径、任意 Python 函数名、菌株档案或评分边作为工具输入。

同轮多次检索建议合并为一组主题词。每个节点执行已验证参数的一次工具结果。模型结果只可提出注释及顺序，实际计算对象来自图状态。Review 的内部工具由后端固定调用。YAML 的 `max_iterations` 限定模型调用预算，代码还限制单次响应接受的工具调用数。

```mermaid
flowchart TD
  M["Master 与计划校验"] --> L["Literature"]
  M --> S["Strain"]
  L --> R["Review"]
  S --> I["Interaction"]
  I --> P["Prediction"]
  I --> O["Optimization"]
  P --> R
  O --> R
  R --> D["经过审核的答复或报告"]
```

图展示职责关系。完整运行顺序与可选分支见第七章。架构参考和使用边界见第三方声明。 [第三方声明](../THIRD_PARTY_NOTICES.md)

## 第七章 LangGraph 工作流

`build_graph` 用 `StateGraph(DesignState)` 注册节点。START 进入 Master，END 结束。自定义事件由 `get_stream_writer` 发出，`astream` 以 `custom` 和 `values` 两种模式分别接收状态事件和状态快照。条件分支只接受经过 Pydantic 校验的 `ExecutionPlan`。同一任务以 `task_id` 作为 Checkpointer 的 `thread_id`。 [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api) · [LangGraph 持久化](https://docs.langchain.com/oss/python/langgraph/persistence)

```mermaid
flowchart TD
  Start["START"] --> Master["Master 与执行计划校验"]
  Master -->|"待澄清"| Ask["发出澄清问题"]
  Master -->|"开放对话"| Chat["返回模型答复"]
  Master -->|"新建或替代需新资料"| Lit["Literature"]
  Master -->|"新建或替代需新资料"| Strain["Strain"]
  Lit --> Join["等待两个并行节点"]
  Strain --> Join
  Join --> Inter["Interaction"]
  Master -->|"替代并复用文献"| Cached["Strain 读取候选"]
  Cached --> Inter
  Inter --> Score["Prediction 等权基线"]
  Score --> Opt["Optimization"]
  Opt --> Review["Review"]
  Master -->|"解释"| Explain["读取原方案、成员和已保存互作"]
  Explain --> Review
  Master -->|"明确移除"| Remove["Prediction 移除并重算"]
  Remove --> Review
  Master -->|"知识与参考资料"| QLit["Literature 检索"]
  QLit --> Review
  Master -->|"知识概念"| Review
  Review -->|"设计类成功"| Report["生成 Markdown"]
  Review -->|"知识答复"| Answer["输出概念与可选引用"]
  Review -->|"审核失败"| Failure["记录失败终态"]
  Ask --> End["END"]
  Chat --> End
  Report --> End
  Answer --> End
  Failure --> End
```

| 路径 | 例子与状态行为 |
| --- | --- |
| 新建 | 必须有受支持的场景。Literature 和 Strain 同时启动，AND 边等待两者再分析互作、评分、优化和审核 |
| 解释 | 读取所选历史方案及原权重、分数和已有边。只有旧任务缺少存档互作时，针对所选成员补算用于审核的边。组合枚举次数为零 |
| 移除 | 用户在当轮明确指定一个实际存在于所选方案的 SIM 编号或名称。原成员与剩余成员在同一评分配置下重算，剩余权重除以其总和。输出一份对照与剩余方案 |
| 替代 | 保留原成员集合供排除。相同场景且已有文献时，Master 可建议跳过文献检索。其余步骤保持完整 |
| 知识问答 | 按受控主题返回本地概念说明。可选文献查询，必经来源检查。答复保存到会话，报告中心只索引实际生成的报告 |
| 开放对话 | Master 在同一次结构化响应中给出自然语言答复。闲聊、润色和围绕上一条答复的讨论写入会话与执行记录。后续设计可以接着此前的澄清和所选方案继续 |

用户从历史消息继续时，`Store.conversation` 只读取本会话截至该任务的最近 8 条请求、答复或澄清消息，每条最多 1200 字符。研究笔记单独保存。提交时把上下文写入启动快照，进程恢复可重用同一份输入。历史版本因“四人上限”留下的澄清会重新读取原始需求中的人数。

澄清任务保存 `DesignRequest`、合并的补充上下文和焦点方案编号，返回 `clarification` 终态。回复澄清生成新任务和新检查点。它会继承正确的来源方案，保持旧记录可审计。用户可显式选择同会话的已完成任务或澄清任务。取消在同一事务内结束任务、消息和未完成尝试，写入 Terminal 后再取消进程内协程。服务重启时使用已保存的请求、业务终态和同步写入的图检查点续跑。 [运行时与恢复流程](PHASE_5_ARCHITECTURE.md)

## 第八章 专业工具模块

这些是服务器内部 Python 工具。Tool Registry 中的 `NoArgs` 定义空对象，表示业务实参来自受控图状态。工具参数中只有 Literature 公开限定主题词，可见性还受当前 Agent 权限限制。

| 工具 | 实现入口与业务参数 | 输出及调用节点 |
| --- | --- | --- |
| `search_literature` | `knowledge.search_literature(online, keywords)`。注册适配器以 `SearchArgs` 校验最多 4 个模型主题词，结合场景固定主题构造 Europe PMC 查询 | Literature 的 `LiteratureResult`，带论文、查询、出处和回退状态 |
| `query_strain` | `knowledge.query_strain(intent)`。用场景和显式排除项筛内置档案 | Strain 的 `list[Strain]` |
| `extract_strain_features` | `knowledge.extract_strain_features(strains)`。抽取角色和接口，逐候选保留原档案中的功能和通路 | Strain 使用的结构化字典 |
| `analyze_metabolic_interaction` | `computation.analyze_metabolic_interaction(strains)`。配对比较 SIM 输入、输出与显式拮抗标记 | Interaction 的 `list[Interaction]` |
| `predict_community_function` | `computation.predict_community_function(strains, weights, network, intent)` 是给定组合评分入口。注册适配器调用 `evaluate_baseline` 对候选前部做等权基准 | Prediction 使用的 `BaselineResult` 和具体组合的 `Scores` |
| `compare_removal` | `computation.compare_removal(focus, target, pool, network, intent)`。计算原成员基准与指定成员移除后的结果 | Prediction 移除节点的 `RemovalComparison` |
| `optimize_community` | `computation.optimize_community(strains, network, intent, avoid, scorer)`。枚举成员集和重复比例去重后的权重排列 | Optimization 的 `OptimizationResult`。Tool Registry 用 `SimulationOptimizer` 调用 |
| `review` | `report.review(pool, plans, literature, network, intent, focus, removal)`。校验来源、边、成员、权重、分数以及原组合排除 | Review 的 `ReviewResult`，失败抛出错误 |
| `generate_design_report` | `report.generate_design_report` 使用已审核产物、审查记录、配置快照、前序任务及比较结果 | Review 的 Markdown 正文，API 随后保存文件 |

下列接口为将来的扩展点。OpenAlex 和 Crossref 属于 **Planned**，需要为统一的 `LiteratureResult` 保留来源标识和各自的证据边界。现有评分器和搜索器可通过 `SimulationScorer` 与 `SimulationOptimizer` 替换，也可增加只处理 SIM 数据的基准算法。 [Europe PMC REST API](https://dev.europepmc.org/RestfulWebService)

## 第九章 微生物数据与科学计算

### 9.1 数据及证据

| 结构 | 可追溯字段与含义 |
| --- | --- |
| Strain | `strain_id` 形如 SIM-001，名称、分类、`source`、场景、角色、`activity`、`functions`、`pathways`、输入输出、文献引用和 `is_simulation`。当前 SIM 档案的文献引用为空 |
| Interaction | 两端成员 ID、关系类型、旧字段 `metabolite`、说明、可空置信度、`relation_basis=simulation_rule`、`evidence_level=simulation`。前端将旧字段显示为抽象接口 |
| Community | ID、名称、场景、成员和相对权重、互作子图、分数、理由及 `score_inputs`。新记录保存逐项输入，旧记录可能缺少该字段 |
| Paper / LiteratureResult | 标题、DOI、年份、期刊、摘要、`abstract_format`、`study_type`、`study_type_basis`、`study_object`、`evidence_note`、核对对象 `verification`、检索主题和降级原因。兼容原有 `source` 与 `url` 字段 |
| Task | 保存原始需求、状态、任务 ID、开始和结束时间、数据快照、来源任务 ID、审核、报告、Agent 与 Tool 事件及模型回退 |

SIM 输出和输入重合时形成有向模拟交叉喂养边，两个成员共享输入时标记模拟竞争。无接口匹配时，同场景不同角色可标记互补，其余为未知。模拟拮抗仅来自显式 `inhibits`，内置样本当前无此标记，使用独立测试样本验证。文献已报道关系、真实代谢模型计算与实验验证属于其它证据层，当前图只使用 SIM 模拟规则。

Europe PMC 的综述或原始研究标识优先来自显式元数据。标题或摘要的词法线索只能生成启发式标记，缺乏信息时为 unverified。原始链接、摘要和数据来源可追溯。审核不逐篇联网核对全文。

固定书目包含观点文章、综述、软件方法和原始研究各一项，保存核验当时的摘要概述与 PubMed 入口。SIM 档案保持空文献关联。 [文献证据与评分基准](EVIDENCE_AND_SCORING_BENCHMARK.md)

### 9.2 确定性公式

设模拟方案有 $n$ 位成员，正权重 $w_i$ 满足 $\sum_i w_i=1$。每位成员有内置模拟活性 $a_i$。令 $A=\sum_i w_i a_i$，$D=\text{不同角色数}/n$，$M=n\min_i w_i$。

对每一无序成员对 $(i,j)$，对出现过的不同关系类型各取一次配置系数，求和后截断到 $[-1,1]$，记为 $r_{ij}$。无边对应 $r_{ij}=0$。如果 $n>1$：

$$
I=\frac{1}{2}\left(1+
\frac{\sum_{i<j} w_i w_j r_{ij}}{\sum_{i<j} w_i w_j}\right).
$$

单成员对照令 $I=0.5$。在 `simulation-v1` 中：

$$
F=100(0.65A+0.25D+0.10I),\qquad
S=100(0.50M+0.50I),\qquad
T=(1-\lambda)F+\lambda S.
$$

$\lambda$ 由 `balanced=0.45`、`stability_first=0.70`、`function_first=0.25` 选择。计算后分别将三个显示值舍入到两位小数。分数维度为 0–100 的演示指标，不能解释为通量、真实稳定概率或生物学效应量。

人数由 `tools/knowledge.py` 中的 `eligible_strains` 核对，至少两位，上限取当前场景扣除排除项后的库存。土壤、水环境目前各有 6 位可用，通用场景有 10 位。`simulation.yaml` 保留 2–4 位成员的整数分区和分母 10，既有三成员基准仍评估 240 次。

较大组合使用随评分快照保存的 `extended_grid: equal-transfer-v1`。对每组 $n$ 位成员，先比较等权 $1/n$，然后依次从一位成员向另一位转移 $1/(2n)$ 的权重。每组有 $1+n(n-1)$ 个正权重配置，按综合分、稳定性选优。土壤五成员对应 6 种成员组合，每组 21 套权重，共 126 次评估。未记录扩展策略的历史快照仍按其原有网格复算。偏好敏感性只改变同一候选方案的综合评分权重。

`backend/simulation_profiles/` 中提供 `simulation-v2-function-priority`。其功能分为 $100(0.80A+0.10D+0.10I)$，三种稳定性权重依次为 0.30、0.70 和 0.15。`MICRO_SCORING_PROFILE` 选择当前版本，默认仍为 v1。设计和替代使用当前配置，解释沿用历史快照，移除用完整历史配置重算前后对照。新建和替代保存 `search_range`。可用 `uv run --locked python -m scripts.replay_scoring` 离线核验。 [命令与回归样例](EVIDENCE_AND_SCORING_BENCHMARK.md#归档与复算)

## 第十章 数据流与核心业务流程

1. 页面将自然语言、可选来源任务和可选焦点方案发送到提交 API。后端检查会话、来源状态及焦点归属，写入 `running`。
2. Master 读取上一轮已验证材料，产出 `DesignRequest`。服务端用 `ExecutionPlan` 固定允许的路径和必经审核。
3. 完整设计并行写入 `literature`、`strains`、`features`、`candidates`。Interaction 向后传递 `interactions`。Prediction 写入 `baseline`、`comparison`，Optimization 写入 `plans` 和 `evaluations`。
4. 解释和移除分支只加载焦点数据。移除额外写入 `removal_comparison`。知识分支不建立群落结果。
5. Review 核对产物和证据，评分型任务保留 `scoring_config` 快照及 `sensitivity`。业务库事务同时发布状态、正式快照、消息、资源、产物和 Terminal，随后用原子替换写 Markdown 文件。
6. 前端先收到过程 SSE，再从任务 API 读取最终结构，切换图、任务检查器和报告。

## 第十一章 API 接口

以下业务路由定义在 `backend/main.py` 与 `backend/workbench_api.py`。本节的 Task 包含状态、回复、工具/Agent 事件和 `intermediate_results`。轻量任务摘要通过 `preview()` 省略事件和完整产物。

| 方法和路径 | 参数或请求体 | 成功响应 | 已知业务错误 |
| --- | --- | --- | --- |
| GET `/api/health` | 无 | 200。服务状态、模式、Simulation、模型提供方、模型名和 `scoring_profile`。Demo 模式模型字段为 null | 健康响应只反映本机服务及配置 |
| GET `/api/overview` | 无 | 200。模式、Agent、档案与书目计数、任务摘要、最近方案 | — |
| GET `/api/strains` | 无 | 200。当前 SIM 档案记录数组 | — |
| GET `/api/literature` | 无 | 200。固定方法书目和已归档任务引用的共享书目，任务保留检索时快照 | — |
| GET `/api/sessions` | 可选 project_id | 200。按最近活动排序的会话索引 | — |
| POST `/api/sessions` | 可选 project_id、title；空请求使用默认项目 | 201。含所属项目、标题和时间的会话 | 404 项目不存在，422 输入无效 |
| GET `/api/sessions/{session_id}` | 会话 ID | 200。项目、会话、消息与按创建时间排列的任务 | 404 会话不存在 |
| POST `/api/sessions/{session_id}/tasks` | `TaskInput`，需求和可选来源及焦点 | 202。已创建任务，初始状态 running | 404 会话或来源不存在，409 来源会话或状态不符或已有运行中任务，422 参数或焦点无效 |
| GET `/api/tasks/{task_id}` | 任务 ID | 200。完整 Task | 404 任务不存在 |
| POST `/api/tasks/{task_id}/cancel` | 任务 ID | 200。取消后的 Task，任务已结束时返回其当前状态 | 404 任务不存在 |
| GET `/api/tasks/{task_id}/events` | 非负整数查询参数 `after`，整数头部 `Last-Event-ID` | 200。UTF-8 `text/event-stream`，终态结束 | 404 任务不存在，422 游标格式错误 |
| GET `/api/tasks/{task_id}/report` | 任务 ID | 200。Markdown 附件，文件名含任务 ID | 404 任务不存在或该任务无报告 |
| GET `/api/reports` | 无 | 200。含实际报告的已完成任务摘要 | — |

| 方法和路径 | 参数或请求体 | 成功响应 | 已知业务错误 |
| --- | --- | --- | --- |
| GET / POST `/api/projects` | POST 需要 name，可选 description | 200 项目列表 / 201 新项目 | 422 名称或输入无效 |
| GET `/api/projects/{project_id}` | 项目 ID | 200 项目 | 404 |
| PATCH `/api/sessions/{session_id}` | title | 200 改名后的会话 | 404、422 |
| GET / POST `/api/sessions/{session_id}/messages` | POST 需要 content | 200 有序消息 / 201 独立研究笔记 | 404、422 |
| GET `/api/tasks/{task_id}/agents` | 任务 ID | 200 运行尝试数组，含工具调用和耗时 | 404 |
| GET `/api/tasks/{task_id}/runtime` | 任务 ID | 200 同一读事务的 task、messages、cursor、runs、artifacts | 404 |
| GET `/api/artifacts` | 可选 task_id | 200 科研产物索引 | 404 指定任务不存在 |
| GET `/api/artifacts/{artifact_id}` | 产物 ID | 200 产物元数据及当时的 content | 404 |

FastAPI 默认同时提供 `/docs`、`/redoc`、`/openapi.json` 和 Swagger UI 的 `/docs/oauth2-redirect` 页面。它们属于框架文档端点。 `TaskInput.user_requirement` 去除首尾空格后须非空，入参上限为 2400 字符。 `source_task_id` 需为 32 位小写十六进制。焦点 ID 需精确属于来源任务。

```json
{
  "user_requirement": "请解释这个历史模拟方案",
  "source_task_id": "0123456789abcdef0123456789abcdef",
  "focus_community_id": "SIM-001-SIM-002-SIM-003"
}
```

示例 ID 须替换为已有会话的实际值。

## 第十二章 前端功能实现

| 工作区功能 | 代码与数据来源 |
| --- | --- |
| 科研总览 | `components/dashboard.tsx` 展示 Overview 计数、最近任务和结果入口 |
| AI 对话工作台 | `components/design.tsx` 展示用户输入、SSE 消息段、历史记录、追问和取消 |
| 任务检查器 | 从 runtime 读取各次真实执行、起止和耗时。检查器可折叠，每个节点可展开输入输出、错误与工具明细 |
| Tool 记录 | 按 run_id 与 call_id 读取每次真实执行，保留重启或取消的尝试。模型回退在消息中单独呈现 |
| 菌群可视化 | `components/visuals.tsx` 提供组分图、互作网络、接口筛选和元素证据 |
| 菌株知识库 | `app/page.tsx` 载入 SIM 档案、角色、来源和方法书目 |
| 报告中心 | 读取报告列表，再载入完整任务。Markdown 使用 React Markdown 渲染，可单独下载 |

对话为默认入口。中栏展示独立消息、笔记、历史追问、计划及科研产物，支持 GFM 表格、代码与数学公式。左栏可选择项目、会话、文献、档案、报告及只读设置。URL hash 切换既有页面。项目、会话、选中的任务及方案 ID 保存在浏览器 localStorage，列表请求返回 404 时清理无效选择。历史任务可选择焦点方案。普通概念答复没有群落结果，历史设计仍可继续选用。

Cytoscape.js 以每个 `Community.members[].strain_id` 为节点 ID。互作的 `source_strain`、`target_strain` 决定边的端点，`interaction_type` 决定样式。接口视图只展示 exchange，边上的标签为抽象接口。点击节点查看档案，点击边查看计算依据。组件在方案或筛选变化时重建图，卸载时销毁实例和 ResizeObserver。

## 第十三章 数据库与持久化

| 存储 | 内容与恢复逻辑 |
| --- | --- |
| `projects`、`sessions`、`messages` | 项目、会话、可独立于任务的消息与笔记。按实际活动时间排序 |
| `agent_runs`、`tool_calls` | 可展开的节点尝试和真实工具执行记录 |
| `artifacts`、共享资源及连接表、`communities` 视图 | 产物归属、跨任务复用和保留评分、证据版本的历史快照 |
| `microsyn.sqlite3.tasks` | 任务 ID、会话外键、状态、时间和 Task JSON。唯一部分索引限制单会话同时只运行一项任务 |
| `microsyn.sqlite3.events` | 自增式整数行 ID、任务外键、类型和事件 JSON，按任务与 ID 建索引 |
| `checkpoints.sqlite3` | LangGraph `AsyncSqliteSaver` 管理每项任务的图状态，按任务 ID 作为 thread ID |
| `reports/{task_id}.md` | Task 上的 Markdown 经过临时文件替换写入。下载接口读取事务已保存的 Task 正文 |

业务库使用 WAL 与外键。事件及对应的 Task 过程摘要在同一 SQLite 事务写入。所有状态读取以 tasks.status 为准。启动后按 launch 与图检查点继续同配置任务，结束遗留尝试；缺失兼容启动输入时保存失败原因。运行锁限制单工作区同时一个后端。完整数据字典、旧库升级和备份命令见 [数据库维护说明](DATABASE_SCHEMA.md)。

## 第十四章 事件与流式通信

一个事件由 `id:`、`event:`、`data:` 和空行组成。ID 来自 SQLite events 行号。SSE 连接和心跳使用冒号注释。服务端用查询参数 `after` 与请求头 `Last-Event-ID` 的较大值作为游标，回放同任务中更大的 ID。接收 Terminal 后前端主动关闭订阅，并回读 Task 终态。

| 类别 | 实际事件 |
| --- | --- |
| Agent 状态 | `agent_started`、`agent_progress`、`agent_completed`、`agent_failed` |
| Tool 状态 | `tool_started`、`tool_completed`、`tool_failed` |
| 回退与澄清 | `model_fallback`、`clarification_required` |
| 用户消息、恢复与终态 | `message_delta`、`task_resumed`、`terminal` |
| 兼容别名 | `step` 对应 Agent 开始、完成、失败。 `delta` 对应 `message_delta` |

`WorkflowEvent` 包含 `event`、`task_id`、`agent_name`、`status`、UTC `timestamp`、`detail`，另有投递 uid、可选 run_id、call_id、公开 snapshot 和工具或消息字段。Terminal 还传递错误详情。前端通过 EventSource 自动续连并以单飞 HTTP 请求核对终态。专业 Agent 的模型回退一并持久化。消息增量为后端已组装的段落，模型的内部 SSE 与浏览器消息流各自处理。

## 第十五章 部署与开发环境

本机测试使用 Windows、Python 3.12.13、uv 0.11.28、Node.js 24.14.0 和 npm 11.18.0。获取代码后，在根目录运行：

```powershell
uv sync --locked
npm --prefix frontend ci --no-audit --no-fund
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -SkipInstall
```

省略 `-SkipInstall` 时，启动脚本先安装依赖，再绑定 `127.0.0.1:8020` 与 `127.0.0.1:3020`。等两个服务就绪，访问工作台与 API 文档。Ctrl+C 停止脚本启动的进程。 `.env` 从 `.env.example` 复制并只存本地。配置方式见第五章。无需凭证的验证可设置 `$env:LLM_PROVIDER = 'demo'`。

分开启动时，以下命令分别放到两个终端。使用其它端口时，Next.js 的代理地址与后端端口必须一致。一个前端目录通常运行一个 Next.js dev 实例。

```powershell
uv run --locked uvicorn backend.main:app --host 127.0.0.1 --port 8020
```

```powershell
$env:MICRO_API_ORIGIN = 'http://127.0.0.1:8020'
npm --prefix frontend run dev -- --hostname 127.0.0.1 --port 3020
```

启动脚本将 stdout 和 stderr 写到 `workspace/logs/`。手动启动输出在相应终端。

| 现象 | 检查 |
| --- | --- |
| 检测到端口被占用 | 使用独立端口或已有服务。前端地址改变时给演示脚本传 `--base-url` |
| 页面无法加载任务 | 查 `/api/health`、Next.js rewrite 地址和后端终端。确认服务使用预期的 `MICRO_WORKSPACE` |
| Health 显示 Demo | 查 `LLM_PROVIDER`、模型名和服务器凭证变量是否可用 |
| 模型 HTTP 错误或超时 | 从安全日志读状态类别。校验账户、Endpoint 和连接情况，查看 Task 的回退事件 |
| 书目显示回退 | 读 `retrieval_issue`，区分超时、网络、HTTP、格式和零结果。核对在线开关 |
| 无法下载某条知识答复或澄清 | 报告中心只索引有 Markdown 的任务 |

## 第十六章 测试与质量保证

```powershell
uv run --locked pytest -q
npm --prefix frontend run typecheck
npm --prefix frontend run build
uv run --locked python scripts/demo.py
```

HTTP Demo 要求按第十五章启动 Demo 模式，默认地址为 `http://127.0.0.1:3020`。实际模型联调在确认 `GET /api/health` 的配置后运行：

```powershell
uv run --locked python scripts/demo.py --live
```

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_persistent_runtime.py` | v0 升级、备份还原、事务回滚、事件去重、资源复用、运行归属、服务重启与异常进程退出 |
| `frontend/e2e/workbench.spec.ts` | 实际浏览器的项目会话、多轮、增量、并行、历史、刷新、取消、断流和窄屏 |
| `tests/conftest.py` | 隔离项目配置，Mock 测试无需真实凭证 |
| `tests/test_workflow.py` | 模拟边、规则分、组合约束、正式任务与报告、解释和移除短路径、澄清恢复、知识分流、取消、SSE 游标与故障审核 |
| `tests/test_conversation.py` | 五成员原句、库存与排除、改人数与切换场景、旧澄清恢复、开放聊天、历史消息范围和模拟结果复算 |
| `tests/test_integrations.py` | 深度检验 DeepSeek 请求和 Function Calling、重复检索合并、并发屏障、Europe PMC Mock、HTTP/协议/Schema 降级、模型超时 |
| `tests/test_provider_switching.py` | 五种供应商请求适配、SSE JSON 与工具调用、凭证隔离、Demo 和地址校验 |
| `tests/test_scoring_benchmark.py` | 评分配置 Schema、确定性排名、约束、工作区内切换、历史复算、证据来源 |
| `scripts/demo.py` | 通过同源代理验证健康、任务、SSE、历史及下载。 `--live` 减少真实调用次数 |

第三阶段本机通过 23 项 pytest 测试、TypeScript 检查与 Next.js 生产构建。Demo 同源链路完成六轮，真实链路执行设计、历史解释、澄清和补充成员共四轮。第三阶段的 Europe PMC 在线返回 6 条资料。

第四阶段在 Windows、Python 3.12.13、uv 0.11.28、Node.js 24.14.0、npm 11.18.0 下测试。pytest 通过 43 项，前端类型检查与生产构建通过。默认端口已有服务，HTTP Demo 使用独立前端 3320 和后端 8320，完成六轮。真实 `deepseek-flash` 使用一次模型请求完成 Master 结构化决策与知识问答，任务 `3ef9e2b04810495b9d188b776e8be6bb`，无模型回退。其他供应商使用 Mock。基准和历史复算记录见 [文献证据与评分基准](EVIDENCE_AND_SCORING_BENCHMARK.md)。

第五阶段的浏览器测试、真实 DeepSeek 任务、SQLite 交叉核对与截图见 [第五阶段验收](PHASE_5_ARCHITECTURE.md)。

对话调整后，在隔离工作区使用真实 `deepseek-flash` 验证了两轮。按原句请求五成员土壤模拟设计，收到 8 次模型响应，执行 8 次 Python 工具调用，评估 126 组成员与权重，输出 3 套五成员方案。接着请助手为方案写展板标题，收到 1 次模型响应，回答使用了上轮成员数，工具调用为 0。两轮均未触发模型回退，文献检索在本次验证中使用本地书目。另一次只读验证载入旧澄清快照，Master 根据“按原要求继续”恢复为五成员设计。

本次 Windows 回归通过 66 项 pytest 测试、5 个 Playwright 浏览器场景、TypeScript 检查和 Next.js 生产构建。独立 Demo 工作区也完成了六轮同源 HTTP 验证，三成员基准仍为 240 次评估。

### 长提示词实测

在新会话原样发送示例。按换行统一为 LF、去掉首尾空白计，原文 1,363 字符，排除编号 `SIM-004` 从第 1,314 个字符开始。两次真实 DeepSeek 设计均核对了发给 Master 的本轮消息与示例逐字相同。另一次写作请求在已有方案的会话中执行。[公开提示词](../data/demo/soil-five-member-prompt.zh-CN.txt)

| 输入 | 观察到的执行路径 | 验收结果 |
| --- | --- | --- |
| 五成员设计，第一次 | 模型识别出人数、偏好与排除项，结构化响应未通过校验，`decision_source=fallback` | 本地规则接手，8 次 Python 工具调用后生成报告 |
| 同一委托，新会话复测 | `decision_source=model`，8 次模型响应，8 次 Python 工具调用 | 生成报告。两次设计均保留 1 套五成员方案，排除项均生效，21 次权重评估均可离线复算 |
| 1,497 字展板写作请求 | `route=chat`，1 次模型响应，工具调用为 0 | 标题和图注承接了上一轮的成员数与可行组合数量，答复存入会话 |

两次设计的 Europe PMC 检索均超时，均采用 4 条本地方法书目。`model_fallbacks` 记录模型侧异常，`literature.retrieval_issue` 记录文献服务异常。本轮正文进入 Master 的上限为 2,400 字符，2,401 字符的 API 请求返回 HTTP 422。历史对话按所选任务向前取最近 8 条，每条至多 1,200 字符。人数、排除项和偏好影响计算。示例中的地块含水情况保留在原始需求中，现行评分输入没有含水量字段。[请求 Schema](../backend/schemas.py) · [会话读取](../backend/store.py) · [评分实现](../backend/tools/computation.py)

## 第十七章 当前已知限制

- **Implemented** 真实菌株身份调查、跨领域数据集契约和项目私有数据入口。第七阶段目录含 20 条真实身份，4 件科研交付来自标准任务文件系统。 [Strain Agent](STRAIN_AGENT_SPECIFICATION.md) · [项目空间](PROJECT_WORKSPACE.md)
- **Partial** NCBI 当前读取分类及有限组装元数据，Europe PMC 候选依赖网络。逐篇全文审核、不同领域表型语料和多实体证据整合仍逐步扩展。 [科学数据来源](SCIENTIFIC_DATA_SOURCES.md)

- **Implemented** 科学库保存经核对的 4 条分类身份、4 条菌株身份、4 条文献和 5 条证据。任务工作区提供版本化文件、工具来源和 ZIP 导出。 [科学目录](SCIENTIFIC_DATA_FOUNDATION.md) · [文件工作区](RESEARCH_WORKSPACE.md)
- **Partial** 文献调研支持固定公开方法语料、可选在线候选检索和确定性审核。技能管理支持清单导入和启停，两个内置 Skill 在研究任务内登记实际使用记录。 [第六阶段架构与验收](PHASE_6_ARCHITECTURE.md)
- **Implemented** 设计使用 10 条虚构 SIM 档案和抽象接口。内置 4 条真实论文书目作为方法背景。工具实际执行并保存结果，SIM 规则分用于同一设定下的方案比较。
- **Planned** 扩展经许可的表型证据和公开观测数据。模拟筛选继续读取随附 JSON，`Strain` 限定 SIM 编号和模拟证据级别，Review 按同一目录核对档案。 [档案读取](../backend/tools/knowledge.py) · [审核实现](../backend/tools/report.py)
- **Partial** Europe PMC 返回依赖网络与查询结果。摘要分类有启发式限制，审核追溯记录和链接，全文和实验条件需要科研人员复核。
- **Partial** 开放式对话需要可用的模型。离线模式可用本地概念说明和确定性设计工具。浏览器展示已组装的答复段落与 Agent 事件。
- **Partial** 模型与 SQLite 部署为本地单进程。缺失的旧评分输入如实展示。不同历史版本应保存明确输入和配置。
- **Planned** 真实 GSMM、FBA、真实实验数据、机器学习训练及真实实验验证。当前软件结果没有实验校准或外部生物验证。

## 第十八章 未来技术路线

下列各项均为 **Planned**，分阶段以来源可追溯、基准可复现和数据适用范围明确为验收前提。

| 阶段 | 目标 | 首个验收件 |
| --- | --- | --- |
| 1 真实档案治理 | 建立版本、出处、许可与证据等级 | 经过来源和用途审查的参考数据规范 |
| 2 GSMM 接口 | 表达模型元数据和版本 | 用非生物合成样例校验输入、错误和追溯 |
| 3 FBA 群落建模 | 评估读入、约束声明、结果呈现的工程契约 | 公开教学模型上的验证记录 |
| 4 实验数据管理 | 整理测量元数据与缺失标签 | 经审阅的数据词典和质量报告 |
| 5 传统机器学习 | 建立可复算基准 | 明确训练与验证分离、误差和不确定性 |
| 6 深度学习与 GNN | 探索经核准的图表示 | 与基准模型的对照与可解释性验证 |
| 7 贝叶斯优化和主动学习 | 研究替代算法与不确定性 | 在合成基准上的成本与稳定性对照 |
| 8 DBTL | 连接 Design、Build、Test、Learn 的记录 | 只读结果登记、人工审阅和版本回放 |
| 9 科研 Agent | 丰富证据评价、工具权限与人审流程 | 针对受控任务的审核与故障回归 |

## 第十九章 开发者维护指南

| 修改 | 实际入口与回归要求 |
| --- | --- |
| 加 Agent | 扩展 `AgentKey` 与输出模型，登记 `OUTPUTS` 及 `agents.yaml`，在 workflow 绑定节点并更新允许路由。写 Mock 测试证明角色限制 |
| 加 Tool | 在 `backend/tools/registry.py` 创建 `ToolSpec`，默认内部工具按需设置 `model_visible=False`，为参数和失败断言写测试 |
| 加数据结构 | 在 `backend/schemas.py` 添加 Pydantic 模型。读已有记录时为新增字段提供兼容默认值。必要时同步 `frontend/lib/api.ts` |
| 加工作流节点 | 在 `backend/workflow.py` 增加节点与 State 字段，检查写入冲突及所有合法路线。对正式产物保持 Review 门槛 |
| 改评分配置 | 编辑 `backend/simulation.yaml`，版本随规则变动更新。保持权重分区和系数约束，核对前后并验证报告快照 |
| 加 API | 在 `backend/main.py` 注册并校验入口，补 404、409 或 422 及成功测试，核对 OpenAPI |
| 加页面 | 扩展 `frontend/app/page.tsx` 的导航和视图分支，复用组件和同源 API，执行类型检查和构建 |
| 加测试 | 复用 `test_workflow.send`、临时工作区和 `HTTPX MockTransport`。模型联调单独执行 |

现有代码中的并行汇合和只读输出例子：

```python
graph.add_edge(["literature", "strain"], "interaction")
```

```python
def predict_community_function(
    strains: list[Strain], weights: tuple[float, ...], network: list[Interaction], intent: Intent,
    config: SimulationConfig = SIMULATION,
) -> Scores:
    return score_from_inputs(scoring_inputs(strains, weights, network, intent, config), config)
```

验证持久化时应检查任务 JSON 与报告中的来源任务、评分输入、计划和审核状态。以测试工作区验证迁移，保留原始生产记录。

## 第二十章 版本记录与技术决策

| 版本或提交 | 变更 |
| --- | --- |
| `945be6f` | 首版本地原型。固定 LangGraph、Demo SIM 数据、SQLite、SSE、网络和报告 |
| `a87ea54c304a3603ee2cf93e06eb5e8ccf9b5560` | 第二阶段。DeepSeek Chat Completions、Agent/Tool Registry、并行节点、模型回退与澄清 |
| 第三阶段 `c157c4f`，FastAPI 0.3.0 | 执行计划控制五种业务路线，复用历史产物，确立证据与计算审核，新增长期技术文档 |
| 第四阶段 `a9a1d23`，FastAPI 0.4.0 | 支持按配置切换模型与评分版本，加入固定证据基准、任务归档核验和多配置回归 |
| 第五阶段 `c4519d4`，FastAPI 0.5.0 | 业务库 v1、项目与消息、独立运行尝试、检查点恢复与科研对话工作台 |
| 对话与人数调整，业务库 v1 | 增加开放对话、库存校验、较大组合权重搜索与旧澄清恢复。长提示词实测见第十六章 |
| 第六阶段，FastAPI 0.6.0，业务库 v2 | 独立科学库、任务文件、扩展研究工具、证据审核与固定语料评测。 [架构与运行记录](PHASE_6_ARCHITECTURE.md) |
| 第七阶段，FastAPI 0.7.0，业务库 v3 | 真实菌株身份调查、多领域数据与来源、项目私有数据集、科研资源与交付区。 [架构与运行记录](PHASE_7_ARCHITECTURE.md) |

重要选择为保持现有 HTTPX 和 LangGraph 技术栈，使用 Pydantic 限定模型建议，由 Python 持有真正的调度、科学计算和文献边界。历史跟踪使用 SQLite Task JSON 和 Checkpointer。报告保存配置快照。尚待完善的工作和验收依据记录在路线图。 [开发路线图](DEVELOPMENT_ROADMAP.md) · [修改前架构审查](PHASE_3_ARCHITECTURE_REVIEW.md)

## 第二十一章 给下一个智能体的启动提示词

> 你正在维护 MicroSynDesign 本地 AI4S 工作台。先查看 Git 状态与实际远端分支，保留用户未提交的修改。阅读 README、技术文档、路线图及第三方声明。所有接口和技术判断以当前代码和运行结果为准。
>
> 从 `backend/workflow.py`、`backend/schemas.py`、`backend/tools/registry.py` 理解执行计划、工具权限和审核门槛。新建、解释、移除、替代、知识问答和开放对话各有路径。复查人数时，按场景候选库及排除条件核算，并运行 `tests/test_conversation.py`。移除对象须由用户明确指定。设计计算只使用 SIM 档案，发布材料区分公开文献证据、算法结果和实验验证。
>
> 复查长提示词时，使用 `data/demo/soil-five-member-prompt.zh-CN.txt` 新建会话，核对末段排除项、1 个成员集合和 21 次权重评估。分别查看 `decision_source`、`model_fallbacks` 与 `literature.retrieval_issue`，用来定位模型校验或检索问题。若本轮涉及真实菌株数据，先核对档案来源、证据类型和 Review 校验的适用范围。
>
> 修改执行行为前读 `docs/DATABASE_SCHEMA.md` 和 `docs/PHASE_5_ARCHITECTURE.md`。使用 `traced` 与 `AgentRun.invoke` 登记实际运行，关联公开摘要、证据和科研产物。新写路径必须同时覆盖重复事件、中断和恢复。
>
> 在独立工作区运行测试并检查 SSE、报告和历史恢复。真实模型使用服务器环境变量及最小联调路径，只记录实际观察到的结果。保留本地开发资料和凭证的忽略规则。
>
> 为新评分假设新增 profile，保留历史快照与旧版本。对照 `docs/EVIDENCE_AND_SCORING_BENCHMARK.md` 复算已归档任务并记录核验范围。
