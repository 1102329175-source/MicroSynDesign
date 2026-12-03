# 菌合万象 · MicroSynDesign

菌合万象是下一代益生菌与功能型微生物群落智能设计平台。统一科学目录通过独立数据集承载人类及动物益生菌、农业与植物、食品发酵、工业、环境与生态、合成群落等研究方向。当前支持公开菌株身份核验、文献调研、项目私有数据集与科研交付。原有 **Simulation** 路线可用自然语言生成、比较和复算虚构群落模拟方案。

[完整技术文档](docs/TECHNICAL_DOCUMENTATION.md) · [工作台架构与验收](docs/PHASE_5_ARCHITECTURE.md) · [数据库 ER 图与迁移](docs/DATABASE_SCHEMA.md) · [开发路线图](docs/DEVELOPMENT_ROADMAP.md) · [文献证据与评分基准](docs/EVIDENCE_AND_SCORING_BENCHMARK.md)

## 菌株调查、文献调研与科学数据

在工作台选择「菌株调查」，输入研究领域、公开菌株名称或保藏编号。任务输出身份、分类、出处、已登记组装与文献以及资料缺口。左栏「科学资源」浏览正式目录和 Simulation 档案，「项目空间」查看私有数据集、候选和任务交付。 [第七阶段架构](docs/PHASE_7_ARCHITECTURE.md) · [数据来源](docs/SCIENTIFIC_DATA_SOURCES.md) · [项目空间](docs/PROJECT_WORKSPACE.md)

在科研对话工作台选择「文献调研」，提交合成微生物群落公开方法的研究请求。该路线核对固定文献集，输出研究对象、证据出处和适用范围，并生成证据 CSV、统计图、审核记录和报告。在线候选检索可用 `MICRO_LITERATURE_ONLINE=true` 启用。

「科学资源」内的「科学数据与数据集」提供来源与版本记录。任务的「科研文件」支持上传、预览、下载和打包。在线菌株候选查询可用 `MICRO_SCIENCE_ONLINE=true` 启用。 [科学数据与导入](docs/SCIENTIFIC_DATA_SOURCES.md) · [文件工作区](docs/RESEARCH_WORKSPACE.md)

## Windows 一键启动

已在 Python 3.12.13、uv 0.11.28、Node.js 24.14.0 和 npm 11.18.0 下验证。使用项目根目录运行以下命令。安装依赖时需要访问 Python 和 npm 包仓库。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

- 工作台 [http://127.0.0.1:3020](http://127.0.0.1:3020)
- API 文档 [http://127.0.0.1:8020/docs](http://127.0.0.1:8020/docs)
- 依赖已安装时可追加 `-SkipInstall`。保持启动终端运行，按 Ctrl+C 停止两个服务。
- 日志在 `workspace/logs/`。业务库 `microsyn.sqlite3` 和图检查点 `checkpoints.sqlite3` 位于工作区。生成报告的任务另存一份 Markdown 到 `reports/`。两个服务使用本机回环地址。
- 首次打开旧工作区会先备份再迁移。备份与恢复命令见 [数据库维护说明](docs/DATABASE_SCHEMA.md)。

## 演示案例

打开网页即进入对话工作台。点击左栏「研究项目」旁的加号可创建项目，再点「新建研究会话」。选择土壤示例并发送，或用「记笔记」保存一条独立的研究记录。

> 设计一个土壤养分转化的模拟群落，包含三个成员，希望兼顾功能互补和稳定性。

也可以直接把“三个”换成“五个”，或在已有方案下回复“改成五个”“再多一位”。当前土壤和水环境各有 6 个可用 SIM 成员，通用场景有 10 个，排除成员会相应减少可用数。人数超过库存时，工作台给出当前范围，你可以调整人数或切换场景。用在线模型时，还可以接着说“把刚才的方案写成一句展板标题”。Demo 模式提供本地模拟设计和预设概念说明。

要复验长需求，可以新建会话，粘贴随仓库提供的 1,363 字委托。它在最后一段排除 `SIM-004`。当前土壤场景因此剩下 5 位候选，应得到 1 套五成员方案，并比较 21 种权重。工作台单条输入上限为 2,400 字符。[复制完整提示词](data/demo/soil-five-member-prompt.zh-CN.txt) · [长提示词实测记录](docs/TECHNICAL_DOCUMENTATION.md#长提示词实测)

右侧检查器显示并行节点、起止时间、输入输出及实际工具调用。中间可切换方案、网络、文献、评分基线、审核与报告。默认 Demo 配置下，上面的三成员示例评估 240 种成员与权重组合，保留 3 个方案。刷新后会从数据库还原消息、运行尝试和产物。

1. 打开「互作网络」，切换「接口交换图」。点选节点或边检查规则，也可展开「节点与边列表」。
2. 回到当前会话，解释、推荐替代或移除成员。解释沿用原方案及分数。收到移除澄清后回复所选成员名或 SIM 编号，系统重算同一方案的移除前后指标。
3. 在「设计报告中心」打开对应任务并下载 Markdown。在「菌株知识库」按名称、编号或角色搜索模拟档案。

用 `LLM_PROVIDER=demo` 启动后可运行 HTTP 演示脚本。它验证六轮任务，包括澄清、替代和概念问答。启用 DeepSeek 时可用 `--live` 验证最小真实流程。

```powershell
uv run --locked python scripts/demo.py
```

第五阶段用 Windows Edge 和正式前端从网页提交真实 `deepseek-flash` 任务，收到 8 次模型响应并完成 8 次 Python 工具调用，刷新后可恢复报告。该次 Europe PMC 超时，使用本地方法书目。环境和证据见 [第五阶段记录](docs/PHASE_5_ARCHITECTURE.md)。

## 可选配置

将 `.env.example` 复制为根目录 `.env` 后按需修改，重启服务。无凭证时仍可运行 Demo，也可用 `LLM_PROVIDER=demo` 强制选择本地模式。

| `LLM_PROVIDER` | 服务端配置 |
| --- | --- |
| `deepseek`（默认） | `DEEPSEEK_API_KEY`，默认模型 `deepseek-flash`。已有 `LLM_API_KEY` 仍可用 |
| `openai` | `OPENAI_API_KEY`、`OPENAI_MODEL`，可选 `OPENAI_BASE_URL` |
| `qwen` | `DASHSCOPE_API_KEY`、`QWEN_MODEL`、所在区域的 `QWEN_BASE_URL`。需要显式关闭思考时设置 `QWEN_ENABLE_THINKING=false` |
| `ollama` | `OLLAMA_MODEL`，默认地址 `http://127.0.0.1:11434/v1`，可选 `OLLAMA_BASE_URL` |
| `openai-compatible` | 网关自己的 `LLM_API_KEY`、`LLM_MODEL`、`LLM_BASE_URL` |
| `demo` | 无需模型凭证 |

选择支持 OpenAI 风格流式响应、JSON 输出和 Function Calling 的模型。供应商切换由服务端配置完成。启用远端模型会发送设计需求和必要会话上下文。DeepSeek 已做真实调用，其余配置完成了 Mock 协议测试。 [DeepSeek](https://api-docs.deepseek.com/api/create-chat-completion/) · [OpenAI](https://platform.openai.com/docs/api-reference/chat/create) · [Qwen](https://www.alibabacloud.com/help/en/model-studio/compatibility-of-openai-with-dashscope) · [Ollama](https://docs.ollama.com/api/openai-compatibility)

- `MICRO_LITERATURE_ONLINE=true` 启用 Europe PMC。留空时模型模式默认在线、Demo 默认使用四条已核对的本地书目。网络异常或无结果时保留回退记录。
- `MICRO_SCORING_PROFILE` 可选 `simulation-v1`（默认）或 `simulation-v2-function-priority`。切换后可按历史快照核验旧任务。
- `MICRO_WORKSPACE` 可指定独立数据目录。依赖锁文件由 uv 和 npm 管理。

## 项目结构与验证

| 路径 | 内容 |
| --- | --- |
| `backend/main.py`、`backend/workbench_api.py`、`backend/execution.py` | REST、SSE 与检查点续跑 |
| `backend/store.py`、`backend/database.py`、`backend/resources.py`、`backend/run_records.py` | 业务事务、版本迁移、科研产物与运行记录 |
| `backend/workflow.py` / `backend/agents.yaml` | LangGraph 图、节点输入输出、职责与工具配置 |
| `backend/llm/` / `backend/agents/` | 模型流式客户端、JSON Schema、Agent 注册与工具调用 |
| `backend/tools/` | 意图、资料检索、规则评分、组合优化和报告 |
| `backend/simulation.yaml` / `backend/simulation_profiles/` | 版本化的评分与权重网格 |
| `frontend/` | Next.js 中文工作台、Cytoscape.js 网络、Markdown 预览 |
| `data/demo/` / `data/knowledge/` | 模拟档案与方法书目 |
| `tests/` / `scripts/demo.py` / `scripts/replay_scoring.py` | 自动化测试、同源 HTTP 演示和离线复算 |

```powershell
uv run --locked pytest -q
npm --prefix frontend run typecheck
npm --prefix frontend run build
npm --prefix frontend run test:ui
```

浏览器测试自动启动独立的 Demo 服务，使用端口 8325 与 3325。Windows 默认使用 Edge，其他系统可在 frontend 下运行 `npx playwright install chromium`。在已启动的 Demo 工作台上运行 `npm --prefix frontend run demo:browser`，浏览器会创建项目、提交设计、刷新并核对报告，截图保存在 `workspace/phase5-preview/`。对已配置的真实 DeepSeek 服务追加 `-- --live` 会发出实际模型请求。

计算层提供 `SimulationScorer` 和 `SimulationOptimizer` 接口。报告保存评分版本、可复算输入和偏好对照。离线复算命令与不同版本的固定样例见 [证据与评分基准](docs/EVIDENCE_AND_SCORING_BENCHMARK.md#归档与复算)。架构参考和依赖来源见 [第三方声明](THIRD_PARTY_NOTICES.md)。
