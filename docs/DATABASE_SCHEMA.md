# 工作区数据库与恢复

适用于第七阶段的 FastAPI 0.7.0。默认数据目录为项目根的 `workspace/`，可通过 `MICRO_WORKSPACE` 指定独立目录。`PRAGMA user_version` 当前业务库为 **3**，独立科学库为 **2**。本地运行产物、备份和凭证由 Git 忽略。

## 关系图

```mermaid
erDiagram
    PROJECTS ||--o{ SESSIONS : contains
    PROJECTS ||--o{ PROJECT_DATASETS : owns
    SESSIONS ||--o{ MESSAGES : contains
    SESSIONS ||--o{ TASKS : owns
    TASKS o|--o{ MESSAGES : generates
    TASKS ||--o{ EVENTS : logs
    TASKS ||--o{ AGENT_RUNS : runs
    AGENT_RUNS ||--o{ TOOL_CALLS : invokes
    TASKS ||--o{ ARTIFACTS : publishes
    TASKS ||--o{ RESEARCH_FILES : owns
    AGENT_RUNS o|--o{ ARTIFACTS : produces
    TASKS ||--o{ TASK_STRAINS : references
    STRAINS ||--o{ TASK_STRAINS : matches
    TASKS ||--o{ TASK_LITERATURE : cites
    LITERATURE ||--o{ TASK_LITERATURE : matches
    TASKS ||--o{ COMMUNITIES : projects
```

`COMMUNITIES` 是只读 SQL 视图。同一组合可以出现在多个任务，查一版结果应同时使用 `task_id` 和 `community_id`。

## 数据字典与权威来源

| 实体 | 主键及主要字段 | 写入时机与用途 |
| --- | --- | --- |
| projects | project_id，name，description，created_at，updated_at | 用户项目，旧会话归入 default |
| sessions | session_id，project_id，title，created_at，updated_at | 持久化会话；第一条需求为默认标题命名，也可通过 PATCH 改名 |
| messages | message_id，session_id，可空 task_id，role，message_type，content，created_at | 请求与助手消息各自保存；独立研究笔记的 task_id 为空。消息使用类型和关联键表达上下文 |
| tasks | task_id，session_id，status，created_at，data，launch | **status 是任务状态的唯一权威字段**。通过 Task Schema 读取的 JSON 保存原始需求、mode、source_task_id、错误、finished_at、评分配置及版本化科学结果。任务提交即启动，created_at 为起始时间。launch 是恢复所需的请求、待澄清来源、供应商、模型和评分配置标识 |
| events | id，task_id，kind，data，event_uid | 已提交的有序日志；沿用旧 events 表及原 ID。新事件有投递 UID，同一任务和 UID 的重复写入不会再次追加消息 |
| agent_runs | run_id，task_id，agent_name，status，input_snapshot，output_snapshot，detail，started_at，finished_at，duration_ms，error | 每次节点尝试单独记录；计划校验后先列出等待或跳过的节点 |
| tool_calls | call_id，run_id，tool_name，arguments，result_summary，status，started_at，finished_at，duration_ms，error | 对应真实 Python 工具的一次执行；通过 run_id 取得任务。耗时单位毫秒 |
| artifacts | artifact_id，task_id，可空 run_id，kind，name，path，created_at | 正式发布的执行计划、文献、候选、互作、等权评分、方案、审核和报告。不同路径只发布实际产生的产物。缺少旧运行记录或复用历史输入时允许为空，通过任务的 source_task_id 回查来源 |
| research_files | file_id，task_id，logical_path，version，sha256，media_type，source，content，可空 run_id | 同路径的不可变版本，业务库保存文件字节。文件来源与发布索引均可关联 AgentRun |
| research_skills | name，version，data，enabled | 已导入文本清单和审阅后的启用状态 |
| project_datasets | dataset_id，project_id，name，version，media_type，sha256，quality，content | 项目私有数据集、解析后的质量记录和原始文件。业务库中保持独立的身份与版本 |
| strains、task_strains | strain_id，is_simulation，档案 JSON；连接表使用任务和档案联合主键 | 共享 SIM 编号，当前约束只接受 Simulation。JSON 保存来源、角色、分类、功能、接口和通路 |
| literature、task_literature | paper_id，curated，文献 JSON；连接表使用任务和文献联合主键 | 有 DOI 时使用小写去空白的 DOI，否则使用原始 URL。一次登记可被多任务引用。任务中的摘要和证据快照保留检索时版本 |
| communities 视图 | task_id，community_id，snapshot，scoring_snapshot，evidence_snapshot，created_at | 从已完成任务的 plans 读取成员、互作、分数等原始结果，查询时投影 |
| checkpoints.sqlite3 | LangGraph 管理 checkpoints、writes | thread_id 等于 task_id。保存图位置、已写入的节点结果与可恢复状态 |
| reports/*.md | 文件名为任务 ID | 完成事务后写入的 Markdown 副本。下载和正式正文读取已提交的业务库；恢复脚本可重建文件 |

数据定义在 [database_schema.sql](../backend/database_schema.sql)，事务及快照读取在 [store.py](../backend/store.py)。接口展示已校验的工具参数和供审阅的结果摘要，详细计算留在任务产物。 [运行摘要](../backend/trace.py) · [资源登记](../backend/resources.py)

## 写入与并发

每条连接启用外键，业务库启用 WAL。写事务使用 `BEGIN IMMEDIATE`，并发写入由 SQLite 串行化。部分唯一索引维持每个会话最多一个 running 任务。消息的复合外键防止把任务消息写进另一个会话。状态由 running 转为 completed、clarification、failed 或 cancelled；只有第一次合法终结会发布 terminal。

一次工具或节点事件与其运行投影同事务提交。任务、终态消息、产物登记、资源引用和 terminal 也在同一事务中提交。注入产物写入错误的测试验证这一组写入会整体回滚。前端用同一读事务内的 task、messages、runs、artifacts 和 cursor 恢复画面，以便后续续接 SSE。

## 历史迁移

业务库 v2 升级 v3 时先备份到 `backups/before-v3-<编号>/`，再增加 `project_datasets`。科学库从 v1 加上 `data_acquisitions` 升至 v2，既有正式快照原字节和历史版本保留。新的领域、组装和多标识字段通过独立科学实体契约读写。 [科学数据契约](SCIENTIFIC_DATA_SOURCES.md)

业务库 v1 升级 v2 时会先备份到 `backups/before-v2-<编号>/`。事务中保留已有产物 ID、目录和运行归属，重建产物索引以支持多个同类型文件，新增文件与 Skill 表。v0 先执行既有迁移再升级到 v2。科学库单独初始化和导入。

1. 服务独占工作区运行锁。首次打开有旧 tasks 表且版本为 0 的业务库时，先用 SQLite Backup API 复制业务库及存在的检查点库到 `backups/before-v1-<编号>/`，检查完整性及外键。
2. 在一个事务中扩展旧三表，导入项目、消息、共享资源和可恢复的运行记录。保留旧 task_id 与 event ID；优先回放规范 Agent 事件，较早版本使用 step 配对。首尾时间缺失时保留空值。
3. 通过外键检查后才写入版本号 1。失败回滚，备份可用于复查。再次打开同版本数据库只初始化连接。更高的未知版本会明确报错。
4. 旧版运行中任务缺少启动输入时会保存失败终态和原因。已归档任务继续可查。新任务带有可恢复请求；重启后的配置不匹配时，页面也会显示原因。

在实际旧库的隔离副本上验证了 5 个会话、10 个任务、20 条迁移消息、16 条运行记录、11 条工具记录和 7 个可追溯产物。逐任务比对全部旧事件 ID、类型与正文一致。核查时原工作区业务库仍为版本 0。

## 备份与恢复操作

从项目根目录运行。先停止占用待备份工作区的服务。两个目标目录应使用新名字。备份包含实际存在的业务、图检查点和科学数据库。恢复会从归档正文重建报告，并从业务库字节重建有归档文件的任务目录。

```powershell
uv run --locked python -m scripts.workspace_db backup workspace workspace/backups/manual-01
uv run --locked python -m scripts.workspace_db restore workspace/backups/manual-01 workspace/restored-01
$env:MICRO_WORKSPACE = 'workspace/restored-01'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start.ps1 -SkipInstall
```

备份也可放在仓库以外的个人目录。恢复验证包括对照历史消息、原始报告、事件游标及任务计数。工作区运行锁随操作系统进程释放；恢复只在单机、同一个工作区及兼容配置内执行。图中尚未提交的外部请求可能再次执行，已完成检查点中的节点可直接复用。

```powershell
uv run --locked pytest -q tests/test_persistent_runtime.py
```
