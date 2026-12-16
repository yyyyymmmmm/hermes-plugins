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

[版本清单](catalog.json) 包含插件与技能包各项的版本和摘要。使用部署功能需要 InkBot-Bridge 0.9.106 或兼容的更新版本。已有同名插件时请先备份并移出插件目录，避免混用两个版本。不要把 inkbot_pack 下的 skills 或 standing-context 直接复制进个人档案。

- 启用 Bridge 后，重启目标网关和控制面板。在 InkBot 的「设置 → 工具与扩展 → 扩展与更新」选择同一档案，检查版本与清单。清单应列出 28 个技能和 5 份提示词和工作区模板、5 份记忆参考模板。技能预览包括配套参考文档。
- 「选择推荐技能」仅勾选四项基础技能中尚未安装或可更新的项目。部署后在新会话中检查技能与所需工具，服务端写入成功不能证明所有联网、浏览器或设备能力已经获得授权。恢复会撤销上次技能部署，不影响历史聊天。
- 通过 Git 安装的插件由 Hermes 追踪来源。安装、启用、重启和服务验证需要分别确认。本地复制的插件需要手动更新。恢复技能不能恢复整个插件，插件回滚需使用自己的插件和配置备份。
- Browser 3.13.2 限定登录提醒。Proactive 0.8.0-beta.5 默认关闭，按需启用读取来源。Screen 1.0.0 需要独立签名的助手。本次不使用 APNs。
- 技能包为[OneDay 中文技能库](https://github.com/yyyyymmmmm/oneday-app/tree/e11e1061b20c61c6a620879a411c54cb1dbe8c1d/hermes-native-skills-cn) 的 InkBot 适配版，保留 [MIT 许可](inkbot-bridge/inkbot_pack/LICENSE)。此包不含手机安装程序或任何用户档案。

本次使用 Hermes Agent 1.0.4 在临时配置中验证。四个插件均引用了部分 Hermes 内部接口，升级 Hermes 前应复测。Bridge 和 Browser 需要支持流式 API 的运行环境。Bridge 的域名匹配规则包含共享托管域名，触发了扫描提醒。不要为跳过提醒而删除跨站点凭证隔离规则。

## 选择、备份与恢复

Bridge 0.9.106 随附 InkBot-Pack 1.2.0。查看清单不会写入档案。安装技能也不会自动授予外部服务、设备或账户权限。

- **技能**　28 项都可选择。推荐项为调研、交付、购物和旅行。其余项目有依赖说明。点技能名称查看新版和文件差异。已有个人改动的目录默认保留，明确选择覆盖后会备份并替换整个目录，包括额外文件。恢复会还原上次版本，首次安装后恢复会移除新增技能。
- **模板**　逐项对照当前和目标全文。合并保留个人内容并维护规则区块。覆盖替换所选文件或字段。写入后重新读取并核对备份。遇到手动编辑或旧预览，请重新读取后再决定。
- **位置**　工作风格写入档案的 `SOUL.md`。系统提示词只改 `config.yaml` 的 `agent.system_prompt`。身份、交付说明和工作区规则写入当前档案的 `workspace/`。请核对当前会话实际使用的工作目录。
- **Hermes 原生记忆**　只有一个入口。选择新增、修改一条或恢复。五份参考模板只提供填写提示。保存的真实内容写入当前档案的 `memories/MEMORY.md`，新会话加载。不会写入 `USER.md` 或新建工作区记忆副本。修改、恢复需要明确确认。若其他会话已改动记忆，需重新读取。
- **备份**　档案下的 `.inkbot-deployment` 和 `.inkbot-prompts` 含个人文件，后者可能包含完整配置和密钥。请限制读取权限，勿上传或分享。恢复技能或模板不会回退插件本身。

### 接口与验收

清单和技能操作使用 `/api/plugins/inkbot-bridge/deployment`。读取时指定 `profile`，可用 `preview` 查看一项。提交时在请求体中传递选中项的 `ids` 和对应的 `tokens`，仅把明确批准替换的技能 ID 放入 `overwrite`。恢复使用 `restore`。

模板操作使用 `/api/plugins/inkbot-bridge/deployment/prompt`。预览返回当前内容、可用操作和摘要。提交时携带本次预览的摘要，修改或恢复记忆还需要 `confirmMemory`。旧摘要被拒绝后重新读取，勿自动重试。发布前在 Bridge 目录运行 `python3 -B -m unittest test_deployment test_prompt_deploy`，并在插件集合根目录运行 `python3 -B build_catalog.py --check`。
