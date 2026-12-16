# 手机互联 (Mobile Link)

Hermes 插件 ID 为 `inkbot-bridge`，管理器显示名为「手机互联 (Mobile Link)」；InkBot 客户端按系统语言显示「手机互联」或 “Mobile Link”。插件提供推送、锁屏批准、设备数据、任务与目标和技能部署。状态接口为 `/api/plugins/inkbot-bridge/status`，使用网关原有鉴权。插件不增加独立的仪表盘标签页。

## 部署注意事项

- 只在自己的测试网关先行试用。插件包含终端、凭证协作、设备访问和任务工具。先检查网关权限及所需功能。避免与旧推送插件并行启用，防止重复注册同名工具或重复处理任务。
- 默认使用 Hermes 根目录下的 `plugin-data/inkbot-bridge/`。不自动复制其他插件的设备、密钥和任务数据库。更换插件后需要重新注册设备。旧数据应保留备份。
- 设备注册接受 `app.inkbot.ios`。推送默认关闭。直连 APNs 需要配置 `INKBOT_APNS_KEY_PATH`、`INKBOT_APNS_KEY_ID`、`INKBOT_APNS_TEAM_ID`，并使用配有推送权限和对应签名的客户端。私有中继模式需要 `INKBOT_PUSH_RELAY_URL`，可选 `INKBOT_PUSH_RELAY_KEY`，中继应支持 HTTPS 和 `POST /v1/push`。私有中继需要加密依赖。将 URL 设置为 `off` 可关闭两种发送方式。
- 沿用客户端现有的密封消息格式、审批分类和协议字段。未引入桌面主题安装器、磁贴技能或 GBrain。

## 版本与许可

从上游 [hermes-hq-push 0.9.102](https://github.com/mrcharlesiv/hermes-hq-plugins/tree/a30edf271dc6455ac60fe9c0a7754b00537887bf/hermes-hq-push) 分叉，保留 [MIT 许可证](LICENSE)。后续升级需同步维护 `plugin.yaml`、`dashboard/manifest.json` 与 `push.py` 中的版本号。使用 Hermes Python 环境在插件目录运行 `python -m unittest test_inkbot_bridge` 做离线检查。

## 0.9.106

此版本附带 InkBot-Pack 1.2.0，为[OneDay 中文技能库](https://github.com/yyyyymmmmm/oneday-app/tree/e11e1061b20c61c6a620879a411c54cb1dbe8c1d/hermes-native-skills-cn) 的 InkBot 适配版，保留 [MIT 许可](inkbot_pack/LICENSE)。

在目标 Hermes 档案安装并启用本目录后，重启对应网关和面板。客户端在「设置 → 工具与扩展 → 扩展与更新」检查当前档案。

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
