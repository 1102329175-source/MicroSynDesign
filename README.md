# MicroSynDesign · 微群智设

面向科研流程和竞赛演示的本地 Web 原型。DeepSeek Master Agent 将自然语言转化为受约束的执行计划。工作台支持新建设计、解释历史方案、移除对照、推荐替代和概念问答。完整设计并行检索文献与档案，经互作分析、规则评分和审核生成 Markdown。模拟实体、抽象接口、相对权重和规则分数均标为 **Simulation**。

[完整技术文档](docs/TECHNICAL_DOCUMENTATION.md) · [开发路线图](docs/DEVELOPMENT_ROADMAP.md) · [文献证据与评分基准](docs/EVIDENCE_AND_SCORING_BENCHMARK.md)

## Windows 一键启动

已在 Python 3.12.13、uv 0.11.28、Node.js 24.14.0 和 npm 11.18.0 下验证。使用项目根目录运行以下命令。安装依赖时需要访问 Python 和 npm 包仓库。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

- 工作台 [http://127.0.0.1:3020](http://127.0.0.1:3020)
- API 文档 [http://127.0.0.1:8020/docs](http://127.0.0.1:8020/docs)
- 依赖已安装时可追加 `-SkipInstall`。保持启动终端运行，按 Ctrl+C 停止两个服务。
- 日志在 `workspace/logs/`。SQLite 保存在 `workspace/`，每个已完成任务另存一份 Markdown 到 `workspace/reports/`。两个服务使用本机回环地址。

## 演示案例

在 AI 对话工作台选择土壤示例并发送。

> 设计一个土壤养分转化的模拟群落，包含三个成员，希望兼顾功能互补和稳定性。

在任务侧栏查看 Agent 状态，在对话中展开真实工具调用记录。使用 Demo 规则时，示例评估 240 个成员与权重组合，保留 3 个方案。第一方案由晨屿、岚桥、青砾组成，模拟权重为 40%、30%、30%，功能规则分 92.40，稳定性指标 95.00，综合分 94.22。

1. 打开「互作网络」，切换「接口交换图」。点选节点或边检查规则，也可展开「节点与边列表」。
2. 回到当前会话，解释、推荐替代或移除成员。解释沿用原方案及分数。收到移除澄清后回复所选成员名或 SIM 编号，系统重算同一方案的移除前后指标。
3. 在「设计报告中心」打开对应任务并下载 Markdown。在「菌株知识库」按名称、编号或角色搜索模拟档案。

用 `LLM_PROVIDER=demo` 启动后可运行 HTTP 演示脚本。它验证六轮任务，包括澄清、替代和概念问答。启用 DeepSeek 时可用 `--live` 验证最小真实流程。

```powershell
uv run --locked python scripts/demo.py
```

第三阶段以 `deepseek-flash` 完成真实联调，Europe PMC 在该次验证中在线返回。环境切换、隔离工作区与端口说明见 [技术文档](docs/TECHNICAL_DOCUMENTATION.md#第十五章-部署与开发环境)。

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
| `backend/main.py` | FastAPI、后台任务、事件回放和报告下载 |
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
```

计算层提供 `SimulationScorer` 和 `SimulationOptimizer` 接口。报告保存评分版本、可复算输入和偏好对照。离线复算命令与不同版本的固定样例见 [证据与评分基准](docs/EVIDENCE_AND_SCORING_BENCHMARK.md#归档与复算)。架构参考和依赖来源见 [第三方声明](THIRD_PARTY_NOTICES.md)。
