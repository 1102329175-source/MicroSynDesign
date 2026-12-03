# 架构参考与第三方声明

MicroSynDesign 参考 Jinwu-agent 本地主仓库 `248c3f4` 和怀柔版 `f98767c`。具体参考为总控与专业 Agent 的职责配置、服务端图编排、会话检查点与前端过程检查器。MicroSynDesign 的软件实现、样例数据与界面均独立编写。 [Jinwu-agent](https://github.com/zby0407/Jinwu-agent)

参考仓库原始代码采用 Apache-2.0。已经检查其根目录的 `NOTICE` 和 `THIRD_PARTY_LICENSES.md`，以及怀柔版的 `webui/NOTICE`。其中记录了 EvoScientist、Anthropic Skills（Apache-2.0），以及 Deep Agents/CLI、Deep Agents UI、Hermes Agent 和 find-skills（MIT）。当前工程通过各自的包管理器安装依赖，锁定版本见 `uv.lock` 和 `frontend/package-lock.json`，适用许可证见各依赖的随包文本。

第五阶段进一步参考 Jinwu 的 WebUI、runtime_api、SubAgent 组织和 EvoScientist 的项目级上下文、SubAgent 工厂与 WebUI 分层。工作区业务数据模型、恢复逻辑和前端实现均由本项目编写。 [Jinwu-agent](https://github.com/zby0407/Jinwu-agent) · [EvoScientist](https://github.com/EvoScientist/EvoScientist)

公式渲染使用 remark-math、rehype-katex 与 KaTeX（MIT），浏览器测试使用 Playwright Test（Apache-2.0）。随包的许可证与字体许可适用。

第六阶段参考 Jinwu 专业工具白名单、来源和发布审核，以及 EvoScientist 工作区、Skills 与评测组织。MicroSynDesign 的实现由本项目编写。BacDive 样本按 DSMZ 的 CC BY 4.0 标注出处。文献样本使用事实型书目和自行撰写的摘要与原文位置记录。 [第六阶段架构](docs/PHASE_6_ARCHITECTURE.md) · [数据许可与来源](docs/SCIENTIFIC_DATA_FOUNDATION.md)
