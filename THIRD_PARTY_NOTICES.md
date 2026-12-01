# 架构参考与第三方声明

MicroSynDesign 参考 Jinwu-agent 本地主仓库 `248c3f4` 和怀柔版 `f98767c`。具体参考为总控与专业 Agent 的职责配置、服务端图编排、会话检查点与前端过程检查器。MicroSynDesign 的软件实现、样例数据与界面均独立编写。 [Jinwu-agent](https://github.com/zby0407/Jinwu-agent)

参考仓库原始代码采用 Apache-2.0。已经检查其根目录的 `NOTICE` 和 `THIRD_PARTY_LICENSES.md`，以及怀柔版的 `webui/NOTICE`。其中记录了 EvoScientist、Anthropic Skills（Apache-2.0），以及 Deep Agents/CLI、Deep Agents UI、Hermes Agent 和 find-skills（MIT）。当前工程通过各自的包管理器安装依赖，锁定版本见 `uv.lock` 和 `frontend/package-lock.json`，适用许可证见各依赖的随包文本。
