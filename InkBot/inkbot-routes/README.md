# InkBot 线路发现（可选）

这是随 [InkBot 套件](../README.md) 分发、独立版本的服务端插件，不随客户端或四项套件升级自动安装。需要支持 `ctx.register_rpc` 和会话授权的 Hermes 网关；按 Hermes 1.0.8 核对。只在允许所有具备 `session:control` 权限的已认证客户端获知监听地址时启用。

## 自动局域网线路（0.2，按需启用）

手机只登录一个已有的 HTTPS 公网入口。公网反代不需要把域名写回插件，手机使用自己已认证的原地址；如果服务器声明了公网地址，必须与原地址一致。没有公网时继续用原局域网入口，不创建公网映射，不从 Host 或转发头猜测域名。

默认仍只读。管理员同意额外的局域网监听后，在提供 Webapp 的档案中通过 `hermes plugins config inkbot-routes` 开启 `lan_tls`（布尔值），再重新加载插件。关闭也需要重新加载，卸载回调会关闭已有监听。若网关进程已显式设置 `INKBOT_ROUTES_LAN_TLS`，则以它为准：仅 `1` 启用。不要把开关写进凭据文件。

要求同一进程内运行已启用认证的 Webapp、可判定唯一私网 IPv4、支持插件卸载回调、`/dev/fd`、`cryptography`、`uvicorn` 与 WebSocket。按 Hermes 1.1.2 的接口实现。不要将这个临时端口暴露到公网。未启用、条件不满足或验证失败时保持原线路，不要求手机另填地址。

1. `discover` 仍只返回原有提示。手机不会向 HTTP 提示地址提交票据或登录态。
2. 已认证客户端用 `plugin.inkbot-routes.secure` 调用 `{}`，要求 `session:control`。插件仅在该 Webapp 的私网 IP 上按需绑定系统分配的端口，返回 `version: 2`、`lan_url` 和 `lan_cert_sha256`（DER 叶证书 SHA-256 的标准 Base64）。私钥只在内存中使用。只接受私网对端和精确 Host，不接受转发头；请求仍走原 Webapp 的认证链。不另开登录页。
3. 客户端限定 TLS 证书及 IP，先用原入口签发的一次性票据连接并比对 `replay_epoch`，成功后才允许该登录的 Secure、HttpOnly 会话与 Webapp 登录绑定 Cookie 用于局域网请求。自动绑定只保存在原账户的钥匙串记录里；退出、手动覆盖或实例变化时失效。重开客户端仍会检查本地路径、可用性与证书。插件卸载、网关重启或私网地址改变后，需由原入口重新确认，不能离线学习新身份。

## 已有可信双线路（可选）

单地址部署不需要配置此项。仅当两个入口都由同一管理员控制、使用有效 TLS 证书、指向同一个已认证网关且允许共享登录时，才在服务端进程环境指定 `INKBOT_ROUTES_TRUSTED_LAN=https://lan.example.com`（局域网 DNS 指向本地反代，也可用证书覆盖的 RFC1918 IPv4 地址）与 `INKBOT_ROUTES_TRUSTED_REMOTE=https://gateway.example.com`。后者必须与运行中的 `webapp.public_url` 一致。不要填共享托管或第三方入口。手机无须录入第二个地址。

满足上述条件时返回两个 HTTPS 源以及 `trusted_routes: true`。客户端还要求当前地址匹配、一次性票据跨入口握手和同一运行实例验证。此模式优先于临时 TLS 入口，管理员维护两个证书。

## 协议

逻辑名 `inkbot.routes.discover`，**线上方法名 `plugin.inkbot-routes.discover`**。Hermes 的 `hermes_cli/plugin_rpc.py` 强制命名空间，裸名不可注册。客户端应通过原有已认证 RPC 连接调用，传 `{}`，不传会话标识。`gateway/session_plugin_rpc.py` 在执行前检查权限。没有 HTTP 旁路或额外工具。

```json
{"version":1,"lan_url":"http://192.168.44.23:8080","remote_url":"https://gateway.example.com"}
```

这是候选入口，不是连通性或身份保证。仅当当前进程正在提供启用认证的 Webapp 时才返回地址。读取 `gateway.run_api._ACTIVE_RUNNER` 和 `gateway/run_runtime_listener.py` 所用的运行态；私有接口不兼容、未就绪或不确定时省略相应字段。未安装或不支持时按方法不存在处理，保留原连接。

- LAN 只取实际 HTTP 监听端口和 RFC1918 IPv4 地址。绑定 `0.0.0.0` 时用可选的 `psutil` 读取本机启用接口，只有唯一候选时才返回；不探测网络。接口可能属于虚拟网络。
- 远程只使用当前 Webapp 挂载的 `listener_public_url`（来自 `webapp.public_url`），限 HTTPS 根地址，不使用独立 Dashboard 的配置。不读取请求 Host、转发头、令牌或猜测公网映射。路径前缀、用户信息、查询、片段和非公网 IP 不返回。
- **发现不代表授权。** 仅使用 v1 时，双 HTTPS 入口必须由管理员显式授权。验证同一实例后共享会话（含续期 Cookie），相当于信任两个入口的运营方。v1 绑定仅在客户端运行期间生效，重启后需从原地址重新发现。插件不签发登录凭据。

## 部署与检查

在仓库根目录检查源码。只在管理员明确选择的目标档案中操作，先将 `HERMES_HOME` 指向该档案；下列安装步骤拒绝覆盖已有目录。优先使用网关的插件热加载，若不支持则在维护时段按正常流程重启。禁用用 `hermes plugins disable inkbot-routes`，并核实旧监听已关闭。

```sh
python3 -B -m unittest discover -s InkBot/routes-tests -v
hermes plugins doctor "$PWD/InkBot/inkbot-routes" --ci
hermes plugins validate "$PWD/InkBot/inkbot-routes" --json
```

授权集成测试需要在能导入 Hermes 的 Python 环境、临时 HOME 与 HERMES_HOME 下运行，普通 Python 会跳过该项。

```sh
src="$PWD/InkBot/inkbot-routes"
dst="${HERMES_HOME:?select a profile}/plugins/inkbot-routes"
mkdir -p "$HERMES_HOME/plugins" && mkdir "$dst" &&
  cp "$src/__init__.py" "$src/plugin.yaml" "$src/README.md" "$dst/" &&
  hermes plugins enable inkbot-routes
```