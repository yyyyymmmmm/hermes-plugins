# Hermes Plugins

面向 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 的 **插件资源库**。

本仓库首页只做索引：收录插件、安装说明、配置样例与排障笔记。后续会持续充实。

## 目录索引

| 目录 | 说明 | 状态 |
|---|---|---|
| [auto-titler/](./auto-titler/) | 按会话创建时间追加北京时间、保护手动标题 | 0.3.2.2 · 可选 |
| [InkBot/](./InkBot/) | 手机互联 · 浏览器 · 主动提醒 · 屏幕共享，共享[套件版本](InkBot/bundle.json) | 四项统一版本 |
| [InkBot/inkbot-routes/](InkBot/inkbot-routes/) | 线路发现与可选局域网 TLS | 0.2.0 · 独立版本 |
| [macos-pipe-compat/](./macos-pipe-compat/) | macOS 终端管道兼容 | 0.1.0 · 可选 |
| [codex-connection-reuse/](./codex-connection-reuse/) | Codex 空闲连接上限 30 秒 | 0.1.0 · 实验 |
| [gateway-skills-fastpath/](./gateway-skills-fastpath/) | 云端技能目录前台等待上限 250 ms，仅 Hermes 1.0.8 | 0.1.0 · 实验 |

可选标题插件位于 [hermes-auto-titler](auto-titler/hermes-auto-titler/)。请勿同时启用同名上游插件。

## 安装与更新

先阅读 [InkBot 套件部署说明](InkBot/README.md)。四个官方插件共用套件版本，可分别启用。可选插件不参加自动更新。发布流程见 [单一版本发版说明](InkBot/RELEASE.md)。


所有可选插件均需手动安装。使用兼容与性能插件前，请先核对各自的 Hermes 版本要求和安装说明。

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