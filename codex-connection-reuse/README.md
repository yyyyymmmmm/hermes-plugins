# Codex 连接复用 · 0.1.0

仅限 Hermes 1.0.8。将未显式配置代理、默认值为 20 秒的 https://chatgpt.com/backend-api/codex 连接空闲上限调至 30 秒。不改变缓存隔离、模型或凭据。独立测试中 24/26 秒可复用；实际网关仍可能重连，不保证加速。

## 可选安装

这是第三方进程内插件，使用 Hermes 私有接口，不符合官方市场校验规则。仅在可信环境审查源码后试用。升级 Hermes 前停用，接口变化时重新验证。不要授权覆盖内置工具。

从仓库或部署包根目录执行，以下以默认档案为例。不要覆盖已存在的目录：

```sh
python3 -B -m unittest discover -s codex-connection-reuse/tests
home="${HERMES_HOME:-$HOME/.hermes}"
mkdir -p "$home/plugins" && mkdir "$home/plugins/codex-connection-reuse" &&
  cp codex-connection-reuse/__init__.py codex-connection-reuse/plugin.yaml "$home/plugins/codex-connection-reuse/" &&
  hermes plugins enable codex-connection-reuse --no-allow-tool-override
```

运行 `hermes plugins list --plain` 核对启用状态。若已安装，先停用，将旧目录备份到 plugins 之外，再按上面的步骤安装。空闲时按原启动方式重启网关，让已有进程使用新代码。

## 停用与恢复

执行 `hermes plugins disable codex-connection-reuse`，空闲时重启网关，再将该目录移出 plugins。如需回退，恢复备份目录及原启用状态。仅禁用并不能撤销已加载到进程内的修改。
