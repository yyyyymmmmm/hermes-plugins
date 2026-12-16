# InkBot-Bridge

Hermes 插件 ID 为 `inkbot-bridge`，管理器显示名为 InkBot-Bridge。插件提供共享任务与目标、会话状态、设备协作和可选推送。状态接口为 `/api/plugins/inkbot-bridge/status`，使用网关原有鉴权。插件不增加独立的仪表盘标签页。

## 部署注意事项

- 只在自己的测试网关先行试用。插件包含终端、凭证协作、设备访问和任务工具。先检查网关权限及所需功能。避免与旧推送插件并行启用，防止重复注册同名工具或重复处理任务。
- 默认使用 Hermes 根目录下的 `plugin-data/inkbot-bridge/`。不自动复制其他插件的设备、密钥和任务数据库。更换插件后需要重新注册设备。旧数据应保留备份。
- 设备注册接受 `app.inkbot.ios`。推送默认关闭。直连 APNs 需要配置 `INKBOT_APNS_KEY_PATH`、`INKBOT_APNS_KEY_ID`、`INKBOT_APNS_TEAM_ID`，并使用配有推送权限和对应签名的客户端。私有中继模式需要 `INKBOT_PUSH_RELAY_URL`，可选 `INKBOT_PUSH_RELAY_KEY`，中继应支持 HTTPS 和 `POST /v1/push`。私有中继需要加密依赖。将 URL 设置为 `off` 可关闭两种发送方式。
- 沿用客户端现有的密封消息格式、审批分类和协议字段。未引入桌面主题安装器、磁贴技能或 GBrain。

## 版本与许可

从上游 [hermes-hq-push 0.9.102](https://github.com/mrcharlesiv/hermes-hq-plugins/tree/a30edf271dc6455ac60fe9c0a7754b00537887bf/hermes-hq-push) 分叉，保留 [MIT 许可证](LICENSE)。后续升级需同步维护 `plugin.yaml`、`dashboard/manifest.json` 与 `push.py` 中的版本号。使用 Hermes Python 环境在插件目录运行 `python -m unittest test_inkbot_bridge` 做离线检查。

## 0.9.105

此版本附带 InkBot-Pack 1.1.0，为[OneDay 中文技能库](https://github.com/yyyyymmmmm/oneday-app/tree/e11e1061b20c61c6a620879a411c54cb1dbe8c1d/hermes-native-skills-cn) 的 InkBot 适配版，保留 [MIT 许可](inkbot_pack/LICENSE)。

在目标 Hermes 档案安装并启用本目录后，重启对应网关和面板。客户端在「设置 → 工具与扩展 → 扩展与更新」检查当前档案。可分别选择调研、文件交付、购物比价和旅行规划。其余 24 项技能和 7 份模板只提供预览。打开三项可部署提示词的差异页时，会读取当前档案对应的文字。技能随 Bridge 一起更新，恢复操作撤销上一次部署，首次安装后的恢复会移除对应技能。用户改过或不受管理的文件不会被覆盖。写操作使用 POSIX 文件锁，适用于 macOS 与 Linux 网关。

只读接口为 GET /api/plugins/inkbot-bridge/deployment?profile=default。预览可另加 preview 参数，值取清单 ID。该接口写入只接收清单内可选技能，安装后请在新会话确认工具的实际可用性。使用 python3 -B test_deployment.py 运行临时目录测试。

## 提示词部署与更新

Bridge 0.9.105 随附 InkBot-Pack 1.1.0。打开差异页可查看当前内容、变更和合并结果。确认后由网关自动写入当前档案。只检查更新不会改动档案。

- 工作风格写入 SOUL.md，保留原名称。系统提示词写入 config.yaml 的 agent.system_prompt。已有渠道或人格覆盖等不明确的配置会阻止写入。
- 工作区规则写入 workspace/AGENTS.md，仅当 terminal.cwd 明确指向该档案的 workspace 且没有更高优先级的规则时可用。
- 预览和提交使用 /api/plugins/inkbot-bridge/deployment/prompt。变更前重新核对版本和内容。档案下的 .inkbot-prompts 保存恢复记录，可能包含完整配置和密钥，请按个人配置保护，勿上传或分享。恢复前也会核对文件。
- catalog.json 记录四个插件和 38 项内容的版本与摘要。技能和模板依赖 Bridge 分发。更新 Bridge 后须再次核对并确认所需变更。
