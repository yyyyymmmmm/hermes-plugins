# InkBot-Bridge

Hermes 插件 ID 为 `inkbot-bridge`，管理器显示名为 InkBot-Bridge。插件提供共享任务与目标、会话状态、设备协作和可选推送。状态接口为 `/api/plugins/inkbot-bridge/status`，使用网关原有鉴权。插件不增加独立的仪表盘标签页。

## 部署注意事项

- 只在自己的测试网关先行试用。插件包含终端、凭证协作、设备访问和任务工具。先检查网关权限及所需功能。避免与旧推送插件并行启用，防止重复注册同名工具或重复处理任务。
- 默认使用 Hermes 根目录下的 `plugin-data/inkbot-bridge/`。不自动复制其他插件的设备、密钥和任务数据库。更换插件后需要重新注册设备。旧数据应保留备份。
- 设备注册接受 `app.inkbot.ios`。推送默认关闭。直连 APNs 需要配置 `INKBOT_APNS_KEY_PATH`、`INKBOT_APNS_KEY_ID`、`INKBOT_APNS_TEAM_ID`，并使用配有推送权限和对应签名的客户端。私有中继模式需要 `INKBOT_PUSH_RELAY_URL`，可选 `INKBOT_PUSH_RELAY_KEY`，中继应支持 HTTPS 和 `POST /v1/push`。私有中继需要加密依赖。将 URL 设置为 `off` 可关闭两种发送方式。
- 沿用客户端现有的密封消息格式、审批分类和协议字段。未引入桌面主题安装器、磁贴技能或 GBrain。

## 版本与许可

从上游 [hermes-hq-push 0.9.102](https://github.com/mrcharlesiv/hermes-hq-plugins/tree/a30edf271dc6455ac60fe9c0a7754b00537887bf/hermes-hq-push) 分叉，保留 [MIT 许可证](LICENSE)。后续升级需同步维护 `plugin.yaml`、`dashboard/manifest.json` 与 `push.py` 中的版本号。使用 Hermes Python 环境在插件目录运行 `python -m unittest test_inkbot_bridge` 做离线检查。
