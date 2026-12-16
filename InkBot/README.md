# InkBot 网关插件

四个插件可以分别维护、分别启用。后台命令和目录名统一使用小写，InkBot 客户端和插件清单显示名使用品牌大小写。Hermes 插件列表以 ID 为准。

| 显示名称 | 后台 ID | 功能 | 查看位置 |
| --- | --- | --- | --- |
| [InkBot-Bridge](inkbot-bridge/README.md) | `inkbot-bridge` | 共享任务、目标、会话状态、设备协作和可选推送 | 插件管理，状态接口 `/api/plugins/inkbot-bridge/status` |
| [InkBot-Proactive](inkbot-proactive/README.md) | `inkbot-proactive` | 主动提醒、待跟进事项和简报 | 插件管理及独立仪表盘页面 |
| [InkBot-Browser](inkbot-browser/README.md) | `inkbot-browser` | 查看与接管智能体浏览器 | 插件管理，健康接口 `/api/plugins/inkbot-browser/health` |
| [InkBot-Screen](inkbot-screen/README.md) | `inkbot-screen` | Mac 屏幕共享与可选控制 | 插件管理，健康接口 `/api/plugins/inkbot-screen/health` |

不包含 GBrain 和 HQ Theme。历史消息加速沿用 Hermes 能力协商。只有网关声明支持时客户端才使用相应接口。插件目录不含手机应用、签名证书、生产数据或已签名的 Mac 应用。

## 上线前

1. 在装有 Hermes 的机器上从本目录运行 `python3 check.py`。脚本在临时目录检查四个插件的发现、名称、版本和 Hermes 校验结果，不启用插件。临时目录只隔离配置，不提供运行不受信任代码的安全沙箱。
2. 使用独立测试网关，备份原配置和插件数据。先禁用对应旧插件，再逐个启用新版。同名工具、定时任务和屏幕控制服务可能冲突。已有设备、任务数据库、提醒状态与授权不会自动搬迁。
3. 在测试环境将所选完整目录放到目标配置的插件目录下，保持目录名与 ID 一致。用 `hermes plugins list` 确认发现，再通过 `hermes plugins enable inkbot-browser` 等命令按需启用。按原来的服务管理方式重启对应面板及网关进程，确认 WebSocket、工具和权限正常。简单复制的安装方式需手动更新。
4. 主动助手从关闭状态开始，按需选择数据来源。Bridge 包含终端和设备相关能力，先审查权限。Apple 推送需自行配置 APNs、签名与通知扩展，客户端构建条件为 `INKBOT_APNS`。屏幕共享必须单独签名并授权 Mac 助手。详见各插件说明。
5. 回滚时先停用新插件，再恢复旧版及对应备份，避免新旧插件同时工作。保留用户历史和原配置，不要把不同版本的数据库直接覆盖到彼此目录。

## 版本与更新

[版本清单](catalog.json) 包含插件与技能包各项的版本和摘要。使用部署功能需要 InkBot-Bridge 0.9.105 或兼容的更新版本。已有同名插件时请先备份并移出插件目录，避免混用两个版本。不要把 inkbot_pack 下的 skills 或 standing-context 直接复制进个人档案。

- 启用 Bridge 后，重启目标网关和控制面板。在 InkBot 的「设置 → 工具与扩展 → 扩展与更新」选择同一档案，检查版本与清单。清单应列出 28 个技能和 10 份模板，其中 3 份可逐项确认应用。只读预览含技能的配套参考文档。
- 调研与地点搜索、文件制作与交付、购物助手和旅行规划按需勾选。部署后在新会话中检查技能与所需工具，服务端写入成功不能证明所有联网、浏览器或设备能力已经获得授权。恢复会撤销上次技能部署，不影响历史聊天。
- 通过 Git 安装的插件由 Hermes 追踪来源。安装、启用、重启和服务验证需要分别确认。本地复制的插件需要手动更新。恢复技能不能恢复整个插件，插件回滚需使用自己的插件和配置备份。
- Browser 3.13.2 限定登录提醒。Proactive 0.8.0-beta.5 默认关闭，按需启用读取来源。Screen 1.0.0 需要独立签名的助手。本次不使用 APNs。
- 技能包为[OneDay 中文技能库](https://github.com/yyyyymmmmm/oneday-app/tree/e11e1061b20c61c6a620879a411c54cb1dbe8c1d/hermes-native-skills-cn) 的 InkBot 适配版，保留 [MIT 许可](inkbot-bridge/inkbot_pack/LICENSE)。此包不含手机安装程序或任何用户档案。

本次使用 Hermes Agent 1.0.4 在临时配置中验证。四个插件均引用了部分 Hermes 内部接口，升级 Hermes 前应复测。Bridge 和 Browser 需要支持流式 API 的运行环境。Bridge 的域名匹配规则包含共享托管域名，触发了扫描提醒。不要为跳过提醒而删除跨站点凭证隔离规则。

## 提示词部署与更新

Bridge 0.9.105 随附 InkBot-Pack 1.1.0。打开差异页可查看当前内容、变更和合并结果。确认后由网关自动写入当前档案。只检查更新不会改动档案。

- 工作风格写入 SOUL.md，保留原名称。系统提示词写入 config.yaml 的 agent.system_prompt。已有渠道或人格覆盖等不明确的配置会阻止写入。
- 工作区规则写入 workspace/AGENTS.md，仅当 terminal.cwd 明确指向该档案的 workspace 且没有更高优先级的规则时可用。
- 预览和提交使用 /api/plugins/inkbot-bridge/deployment/prompt。变更前重新核对版本和内容。档案下的 .inkbot-prompts 保存恢复记录，可能包含完整配置和密钥，请按个人配置保护，勿上传或分享。恢复前也会核对文件。
- catalog.json 记录四个插件和 38 项内容的版本与摘要。技能和模板依赖 Bridge 分发。更新 Bridge 后须再次核对并确认所需变更。
