# 屏幕共享 (Screen Sharing)

macOS 14 以上的 Hermes 网关可使用此插件提供屏幕共享。首次使用默认关闭共享和控制。启用后默认仅允许主配置。插件不迁移旧助手的权限、状态或设置。

1. 在测试网关确认其他屏幕插件及共享会话已停止，避免多个插件同时接管显示服务。安装本目录为 Hermes 插件并启用。重新启动当前使用的 Hermes 服务。
2. 在 Mac 上运行 `scripts/build-screen-helper.sh --identity "<签名身份>"`，将构建出的 `.build/inkbot-screen/InkBot-Screen.app` 放进“应用程序”。签名使用自己的 Apple 团队，标识为 `app.inkbot.screen`。临时签名不支持共享。
3. 由 Mac 所有者在本机使用 `hermes inkbot-screen enable --team-id <签名团队ID> --profiles default`，再使用 `hermes inkbot-screen grant` 授予录屏权限。需要控制时才另加 `--control` 并授权辅助功能。
4. `hermes inkbot-screen status` 查询状态，`hermes inkbot-screen doctor` 检查网关兼容性。登录后的健康检查接口为 `GET /api/plugins/inkbot-screen/health`。插件在插件列表中可查，无单独的网页标签。
5. 使用 `hermes inkbot-screen disable` 关闭共享。升级前先关闭共享，使用同一签名团队重新构建对应版本的 Mac 助手，再检查授权。

网关显示服务接口变更时，兼容性检查会阻止加载。升级 Hermes 后请先在测试网关确认接口匹配。
