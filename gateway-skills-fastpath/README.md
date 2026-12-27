# 云端技能目录等待优化 · 0.1.0

**可选的进程内插件，未通过官方市场 `no core override` 检查。** 仅在可信环境审核源码后手动安装，不是手机端自动部署项。仅支持 Hermes 1.0.8。借用内部常量将云端技能目录刷新线程的 join 从 5 秒改为 250 毫秒。不是完整首字或整个刷新阶段的上限。网络请求、权限校验、过期及失效策略保持原样。迟到的目录下轮使用；新授权或撤销的目录展示可能延至下轮。插件不读取凭据、不记录内容。重载卸载时恢复原值，遇到不同版本或非默认值不接管。关闭：`hermes plugins disable gateway-skills-fastpath`，确认网关重载及 restored 日志。升级 Hermes 前请先停用，升级后重新评估。

## 手动安装与验证

在解压根目录运行以下命令。先确认当前档案和版本；目录已存在会停止，不覆盖已有文件。已启用同版本的用户无需重复安装。

```sh
set -eu
home="${HERMES_HOME:-$HOME/.hermes}"
mkdir -p "$home/plugins"
mkdir "$home/plugins/gateway-skills-fastpath"
cp -R gateway-skills-fastpath/. "$home/plugins/gateway-skills-fastpath/"
hermes plugins doctor "$home/plugins/gateway-skills-fastpath" --ci
hermes plugins enable gateway-skills-fastpath
hermes plugins list --user --plain
```

列表表示启用状态，不代表运行时参数已生效。核对当前网关日志中 `gateway-skills-fastpath: active` 的 PID 与 `join=0.25 http=10.0`；没有记录时先核实版本及重载状态。停用应看到同一网关的 `restored` 和 `join=5.0`。若未重载，请在空闲时重启网关后复查。测试需使用可导入 Hermes 1.0.8 源码的 Python 环境。
