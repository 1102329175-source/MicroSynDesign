# 项目空间

项目页面集中显示研究任务、历史会话、已登记交付物、私有数据集及联网候选。进入具体任务可看到研究需求、执行计划、Agent 和工具记录、工作文件和可下载的产物。在另一个页面刷新仍可按任务地址恢复详情。

任务工作区沿用 `projects/{project_id}/runs/{task_id}/` 和现有文件元数据。页面将实际文件记录展示为输入、过程和交付三组。目录按需读取，可按文件类型和路径筛选，展示版本、大小及更新日期。用户写入输入文件，Agent 文件工具拒绝写入 `inputs/`。

项目数据集支持 UTF-8 CSV、TSV 和 JSON 对象数组。导入记录唯一列名、缺失值、去重后行数、原始字节 SHA-256 和版本。相同最新内容的重复上传返回原版本。保留原始文件和质量样本供项目成员查阅。数据可重新下载，保存在对应项目的业务库，训练资格为 false。

任务文件预览支持 Markdown、文本、CSV、TSV、JSON、PNG、JPEG、静态 SVG 及有限页数的 PDF 文本。SVG 预览检查元素和属性，下载保留原始字节。PDF 原文件由下载提供。项目范围按请求中的项目、任务和文件身份一并校验。

| 接口 | 用途 |
| --- | --- |
| `GET /api/projects/{project_id}/space` | 项目资料、会话、最近任务、数据集和交付物 |
| `GET /api/projects/{project_id}/runs/{task_id}` | 项目范围内的执行记录与交付物 |
| `GET .../file-tree`、`GET .../files?directory=results` | 文件树和按需加载的目录 |
| `GET/POST /api/projects/{project_id}/datasets` | 查看和导入项目私有数据集 |
| `GET /api/projects/{project_id}/acquisitions` | 查询项目范围内仅候选的在线获取记录 |

共享资源当前通过私有数据集管理。通用共享目录、Excel 解析及大文件存储分阶段扩展。 [产物索引](ARTIFACTS_DESIGN.md) · [文件持久化](RESEARCH_WORKSPACE.md)
