# macOS 终端管道兼容 · 0.1.0

仅在 macOS 且上游代码特征匹配时，对 513–4096 字节的终端管道写入改用后台线程，降低子进程启动前阻塞风险。其他大小沿用原实现。已在 Hermes 1.0.8 验证；上游修复后请停用。

## 可选安装

这是第三方进程内插件，使用 Hermes 私有接口，不符合官方市场校验规则。仅在可信环境审查源码后试用。升级 Hermes 前停用，接口变化时重新验证。不要授权覆盖内置工具。

从仓库或部署包根目录执行，以下以默认档案为例。不要覆盖已存在的目录：

```sh
python3 -B -m unittest discover -s macos-pipe-compat/tests
home="${HERMES_HOME:-$HOME/.hermes}"
mkdir -p "$home/plugins" && mkdir "$home/plugins/macos-pipe-compat" &&
  cp macos-pipe-compat/__init__.py macos-pipe-compat/plugin.yaml "$home/plugins/macos-pipe-compat/" &&
  hermes plugins enable macos-pipe-compat --no-allow-tool-override
```

运行 `hermes plugins list --plain` 核对启用状态。若已安装，先停用，将旧目录备份到 plugins 之外，再按上面的步骤安装。空闲时按原启动方式重启网关，让已有进程使用新代码。

## 停用与恢复

执行 `hermes plugins disable macos-pipe-compat`，空闲时重启网关，再将该目录移出 plugins。如需回退，恢复备份目录及原启用状态。仅禁用并不能撤销已加载到进程内的修改。
