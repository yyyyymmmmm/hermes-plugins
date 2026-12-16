# InkBot 网关插件

四个插件可以分别维护、分别启用。后台命令和目录名统一使用小写，InkBot 客户端和插件清单显示名使用品牌大小写。Hermes 插件列表以 ID 为准。

| 显示名称 | 后台 ID | 功能 | 查看位置 |
| --- | --- | --- | --- |
| [InkBot-Bridge](inkbot-bridge/README.md) | `inkbot-bridge` | 共享任务、目标、会话状态、设备协作和可选推送 | 插件管理，状态接口 `/api/plugins/inkbot-bridge/status` |
| [InkBot-Proactive](inkbot-proactive/README.md) | `inkbot-proactive` | 主动提醒、待跟进事项和简报 | 插件管理及独立仪表盘页面 |
| [InkBot-Browser](inkbot-browser/README.md) | `inkbot-browser` | 查看与接管智能体浏览器 | 插件管理，健康接口 `/api/plugins/inkbot-browser/health` |
| [InkBot-Screen](inkbot-screen/README.md) | `inkbot-screen` | Mac 屏幕共享与可选控制 | 插件管理，健康接口 `/api/plugins/inkbot-screen/health` |

不包含 GBrain 和 HQ Theme。历史消息加速沿用 Hermes 能力协商。只有网关声明支持时客户端才使用相应接口。插件目录不含手机应用、签名证书、生产数据或已签名的 Mac 应用。

## 按需安装

每行独立执行，只选需要的插件。以下命令会从默认分支安装，保持禁用。要锁定版本，可在命令末尾追加 `--ref` 和已审查的完整 40 位提交 SHA。

```bash
hermes plugins install 'https://github.com/yyyyymmmmm/hermes-plugins.git#InkBot/inkbot-bridge' --no-enable
hermes plugins install 'https://github.com/yyyyymmmmm/hermes-plugins.git#InkBot/inkbot-proactive' --no-enable
hermes plugins install 'https://github.com/yyyyymmmmm/hermes-plugins.git#InkBot/inkbot-browser' --no-enable
hermes plugins install 'https://github.com/yyyyymmmmm/hermes-plugins.git#InkBot/inkbot-screen' --no-enable
```

## 测试与启用

1. 如已克隆仓库，在装有 Hermes 的机器上从本目录运行 `python3 check.py`。脚本在临时目录检查四个插件的发现、名称、版本和 Hermes 校验结果，不启用插件。临时目录只隔离配置，不提供运行不受信任代码的安全沙箱。
2. 使用独立测试网关，备份原配置和插件数据。先禁用对应旧插件，再逐个启用新版。同名工具、定时任务和屏幕控制服务可能冲突。已有设备、任务数据库、提醒状态与授权不会自动搬迁。
3. 如选择离线安装，将所选完整目录复制到测试配置的插件目录下，保持目录名与 ID 一致。用 `hermes plugins list` 确认发现，再通过 `hermes plugins enable inkbot-browser` 等命令按需启用。按原来的服务管理方式重启对应面板及网关进程，确认 WebSocket、工具和权限正常。简单复制的安装方式需手动更新。
4. 主动助手从关闭状态开始，按需选择数据来源。Bridge 包含终端和设备相关能力，先审查权限。Apple 推送需自行配置 APNs、签名与通知扩展，客户端构建条件为 `INKBOT_APNS`。屏幕共享必须单独签名并授权 Mac 助手。详见各插件说明。
5. 回滚时先停用新插件，再恢复旧版及对应备份，避免新旧插件同时工作。保留用户历史和原配置，不要把不同版本的数据库直接覆盖到彼此目录。

## 更新

四个插件共享仓库，各自按 ID 更新。先备份配置和数据，再用 `hermes plugins check-updates` 查看状态。若 Hermes 已记录安装来源且支持更新，可用 `hermes plugins update inkbot-browser` 单独更新浏览器插件。更新后重启相关服务并复查。若提示无法追踪来源，请先检查安装记录，手动复制的版本需要手动替换。推送仓库不会自动更新正在运行的网关。

维护时同步更新对应插件的 plugin.yaml、dashboard/manifest.json 和运行时版本，保留各目录的 LICENSE 与来源说明。

本次使用 Hermes Agent 1.0.4 在临时配置中验证。四个插件均引用了部分 Hermes 内部接口，升级 Hermes 前应复测。Bridge 和 Browser 需要支持流式 API 的运行环境。Bridge 的域名匹配规则包含共享托管域名，触发了扫描提醒。不要为跳过提醒而删除跨站点凭证隔离规则。
