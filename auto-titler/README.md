# 会话自动标题 · 0.3.2.2（InkBot 版）

模型只负责分类和主题。插件通过 Hermes 读取 `started_at`，以 `Asia/Shanghai` 格式化为 `一级分类｜二级分类｜YY-MM-DD｜HH-MM`。跨日续聊、重试、重新命名都沿用会话创建时间，不采用模型提供的日期。没有有效时间则不写入；重名使用数字后缀。仅有一个分类时补「通用」。手动标题优先；不会批量改写历史会话。

## 安装或升级

已在 Hermes Agent 1.0.8、Python 3.14 验证。需要系统时区数据或 tzdata。使用 Hermes 私有接口，升级后请复测。此版本与上游共享插件 ID，不要同时装两份。先退出运行中的网关并备份目标档案配置。下列命令从解压包根目录执行，使用默认档案或显式 HERMES_HOME。请逐步确认，勿覆盖已有备份。

```sh
set -e
home="${HERMES_HOME:-$HOME/.hermes}"
plugin=hermes-auto-titler
mkdir -p "$home/plugins" "$home/backups"
if [ -e "$home/plugins/$plugin" ]; then
  backup=$(mktemp -d "$home/backups/title-prev.XXXXXX")
  mv "$home/plugins/$plugin" "$backup/"
  printf '原插件备份：%s\n' "$backup"
fi
cp -R auto-titler/hermes-auto-titler "$home/plugins/"
hermes plugins enable hermes-auto-titler --no-allow-tool-override
hermes config set plugins.entries.hermes-auto-titler.llm.allow_task_override true
hermes config set plugins.entries.hermes-auto-titler.settings.first_title_mode plugin
hermes config set plugins.entries.hermes-auto-titler.settings.custom_instructions '需要改名时，title 仅输出一级分类｜二级分类。一级为项目、产品或领域，二级为具体主题，简短明确。不要输出日期、时间、重名后缀或任何敏感信息。系统按会话创建时间追加北京时间；判断是否改名时忽略已有时间与重名后缀。'
hermes config set auxiliary.title_generation.enabled false
```

重新启动网关，运行 `/autotitler status`，在未手工命名的新会话完成一轮对话。等待异步命名，核对后两段是否等于会话开始的北京时间。若无标题，检查日志、辅助模型授权和 `title_source`。请勿把固定日期写进提示词。模型标题会使用会话内容并产生辅助请求费用。切换回上游前停用插件，移出当前目录，恢复备份及原配置再重启；直接更新上游会覆盖本版格式逻辑。

## 来源与修改

基于 [Vocllum/hermes-auto-titler 0.3.2.1](https://github.com/Vocllum/hermes-auto-titler/tree/197240312f8c4d4b42ae1068a727789bf2a28474)，保留 [Apache-2.0 许可](./hermes-auto-titler/LICENSE)。这是独立修改版，非上游发行。模块目录改名为 `inkbot_title_clock`，修改入口、清单、会话时间读取、模型提示及候选比较和写入路径；新增 `clock.py` 和回归测试。可在插件根目录运行 `python3 -B -m unittest discover -s tests`。
