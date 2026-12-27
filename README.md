# Hermes Plugins

面向 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 的 **插件资源库**。

本仓库首页只做索引：收录插件、安装说明、配置样例与排障笔记。后续会持续充实。

## 目录索引

| 目录 | 说明 | 状态 |
|---|---|---|
| [auto-titler/](./auto-titler/) | 按会话创建时间追加北京时间、保护手动标题 | 0.3.2.2 · 可选 |
| [InkBot/](./InkBot/) | 手机互联 · 浏览器 · 主动提醒 · 屏幕共享，手机互联 0.1.7，其余 0.1.1 | 四个正式插件 |
| [macos-pipe-compat/](./macos-pipe-compat/) | macOS 终端管道兼容 | 0.1.0 · 可选 |
| [codex-connection-reuse/](./codex-connection-reuse/) | Codex 空闲连接上限 30 秒 | 0.1.0 · 实验 |
| [gateway-skills-fastpath/](./gateway-skills-fastpath/) | 云端技能目录前台等待上限 250 ms，仅 Hermes 1.0.8 | 0.1.0 · 实验 |

[0.1.9 部署包](https://github.com/yyyyymmmmm/hermes-plugins/releases/tag/inkbot-bridge-v0.1.9) 包含四个正式插件及四个可选插件。手机互联仍为 0.1.7。三个兼容与性能插件不通过市场校验，所有可选插件均需手动安装。

## 使用方式

请先阅读 [部署说明](./InkBot/README.md) 和所需插件的独立说明。自动标题使用 [InkBot 修改版](./auto-titler/)，不要与同名上游插件并装。

## 贡献约定（草案）

- 每个插件一个独立文件夹  
- 至少包含清晰的 `README.md`（安装、配置、兼容版本、排障）  
- 若包含自研代码：附 `plugin.yaml`  
- 不要提交 API key / `.env` / 私人配置

## 相关仓库

- Skill 资源库：https://github.com/yyyyymmmmm/hermes-skills  
- InkBot App：见 InkBot 目录说明  

---

维护者：[@yyyyymmmmm](https://github.com/yyyyymmmmm)（Inkroot）