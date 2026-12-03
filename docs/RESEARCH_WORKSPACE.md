# 科研文件工作区

每个新任务初始化 `workspace/projects/{project_id}/runs/{task_id}/`。目录含 `inputs`、`literature`、`scripts`、`intermediate`、`results`、`figures`、`reviews`、`logs`。完成时写入 `manifest.json`，有报告时同步 `report.md`。文件列表按逻辑路径分组，每一次正文变化产生独立文件 ID 和版本。

浏览器在任务结果中提供「科研文件」。支持上传、预览 Markdown、文本、CSV 和已许可的栅格图片，支持文件下载、清单和 ZIP 下载。PDF 提供下载，Python PDF 工具从任务文件读取有限页数。每个文件版本保存字节、媒体类型、哈希、来源、时间及生成它的 AgentRun。备份复制 SQLite，任务文件的字节与元数据可从业务库恢复。

| 入口 | 用途 |
| --- | --- |
| `GET /api/projects/{project_id}/runs/{task_id}/files` | 目录文件与版本列表 |
| `POST .../files?name=notes.csv` | 用 `application/octet-stream` 上传到 inputs |
| `GET .../files/{file_id}`、`GET .../files/{file_id}/preview` | 下载和预览 |
| `GET .../manifest`、`GET .../bundle` | 按当前存档输出清单和 ZIP |

路径由项目与任务身份查得，文件名只接受受控一级目录与有限扩展名。服务对符号链接、重解析点、非普通文件及硬链接做检查。文件接口按项目与任务关系验证范围，当前部署面向本机单用户。每文件限 2 MiB，每任务限 100 个版本与 32 MiB。服务直接读取业务库存档中的字节，物理目录便于本机查阅。文件预览按媒体类型输出，Markdown 预览跳过原始 HTML 和外部图片。ZIP 使用受控的逻辑路径。

`research_files` 保存工作文件，`artifacts` 保存发布索引。同一任务可有多个 `research_file`。最终发布事务核对文件、任务和 AgentRun 归属。失败任务的中间文件仍可检查，报告发布由审核门槛控制。清单还记录数据和方法版本及已持久化的 ToolCall。 [文件实现](../backend/research_files.py) · [数据库结构](DATABASE_SCHEMA.md)
