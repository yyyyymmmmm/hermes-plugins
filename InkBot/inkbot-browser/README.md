# InkBot-Browser

在 InkBot 上查看已启用此插件的智能体浏览器，必要时接管操作。Hermes 插件 ID 为 `inkbot-browser`，面板 API 挂载于 `/api/plugins/inkbot-browser`。管理器中可查看插件，独立网页标签默认隐藏。

## 启用与维护

- 在需要的 Hermes 配置中单独安装和启用。停用同一配置中的旧浏览器插件后再启用，避免重复注册 `browser_ask_user`。重启负责面板和智能体的进程。
- 默认沿用已有浏览器。需要专属 Chrome 时，在网关与智能体进程设置 `INKBOT_BROWSER_OWN_CHROME=1`。可选 `INKBOT_BROWSER_ON_DEMAND=1` 按需启动。浏览器管理会修改已启用配置的浏览器设置，建议先备份。
- 默认不复制旧插件的数据或配置，不向其他智能体安装插件。新状态目录为 `<Hermes 根目录>/inkbot-browser`。云浏览器使用自选的 Browser Use 账号。仅在受信任的已认证面板中使用，勿将 Chrome 调试端口暴露到公网。
- 检查更新使用 `hermes plugins check-updates`。已通过可追踪来源安装的插件可以用 `hermes plugins update inkbot-browser` 更新。通过手动复制安装时需要手动更换源码。
- 在有 PyYAML、FastAPI、websockets 的 Python 环境中运行 `python -m unittest discover -s tests`。浏览器集成测试需显式提供 `INKBOT_TEST_CHROME` 可执行路径。

基于 [Hermes HQ Browser 3.13.1](https://github.com/mrcharlesiv/hermes-hq-plugins/tree/a30edf271dc6455ac60fe9c0a7754b00537887bf/hermes-hq-browser) 修改，wire schema 已统一为 inkbot-browser.*，保留 [MIT 许可](LICENSE)。InkBot 浏览器 0.1.0 仅在浏览相关回合提供操作提示，用户主动接管时不要求尝试密码库。
