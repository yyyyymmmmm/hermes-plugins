# InkBot 扩展套件发布

官方套件只在 `bundle.json` 维护一个版本。手机互联、浏览器、主动提醒、屏幕共享随套件发布。四个组件仍分别核对运行状态、权限和文件摘要。模板、用户设置、自定义技能和独立签名的 Mac 助手不随套件版本改写。

从 0.1.17 起第五项 `InkBot/inkbot-routes` 随包分发，独立版本取自其 `plugin.yaml`。`catalog.json` 和 `InkBot-Release.json` 沿用 schema 1，`plugins` 必须恰好四项且版本与套件一致。顶层 `optionalPlugins` 按 ID 索引，记录 `version` 和与正式组件同算法的 `sha256`，不使用套件的 `changedIn`。旧客户端忽略扩展字段，旧网关仍仅替换原四项。线路发现单独安装和升级，不能借套件更新打开 `lan_tls`。

## 准备

在仓库外保存上一份正式发布包的 `InkBot/catalog.json`，修改套件版本，进入 InkBot 目录执行以下步骤。

```sh
python3 -B build_catalog.py --sync /path/to/previous/catalog.json
python3 -B build_catalog.py --check
python3 -B -m unittest test_catalog
python3 -B check.py
```

使用临时 HOME 和 HERMES_HOME，在包含 Hermes 依赖的 Python 环境运行 `python3 -B -m unittest discover -s routes-tests -v` 和四个组件的回归测试。对比清单中的 `changedIn`，仅内容发生变化的组件推进提醒版本。保留用户的启用状态，禁止把缺失组件、未知版本或自定义副本直接当作旧版覆盖。

## 本机验证

```sh
python3 -B release_bundle.py --previous-catalog /path/to/previous/catalog.json --output /path/to/local
```

上一正式版 0.1.9 仅有 ZIP 和校验文件，先用 `shasum -a 256 -c InkBot-Hermes-Plugins-0.1.9.zip.sha256` 校验，再解出 `InkBot/catalog.json` 作为基线。不要用 main 上未正式发布的目录代替。

本机产物含 ZIP、SHA-256 校验文件和 InkBot-Local 清单。该清单不带发布提交，手机客户端和在线升级接口均拒绝用它发起下载。

管理员可通过宿主 Python 调用 `inkbot-bridge/suite_updates.py` 的 `install_local(home, manifest, archive, previous=...)`。previous 必须对应已安装的受信任文件。操作会检查实时任务、队列和运行租约，并保留旧目录。仅在官方服务管理器确认可恢复时申请空闲重载。核对四个服务和权限开关，成功后用 `confirm_local(home, backup)` 确认。若需要恢复，在空闲时用 `rollback_local(home, backup)` 并重新加载旧版。切勿强制停止运行中的任务。

## 在线发布

在干净且经过审核的发布提交上执行以下命令。打包工具不会自行推送、打标签或上传。

```sh
python3 -B release_bundle.py --online --previous-catalog /path/to/previous/catalog.json --output /path/to/release
```

发布标签 `inkbot-plugins-v<版本>` 必须指向清单中的提交。将 ZIP、ZIP 的 SHA-256 文件和 `InkBot-Release.json` 一起放入同一份正式发布。先校验下载内容再将发布设为最新。勿移动旧标签。

手机优先从固定官方仓库的 `releases/latest/download/InkBot-Release.json` 检查，只存储公开元数据。限流时等待源服务给出的恢复时间。上次成功结果仅用于显示。客户端提交目标版本和提交号，主机独立核对发布清单、包摘要、目录与权限。没有管理接口的旧主机需先用本机方式升级一次。

## 生效与恢复

立即更新遇到活动任务时暂停。空闲时更新允许取消排队，预约有效期为一天。受支持的 launchd 主机只申请非强制空闲重启。其他主机需要管理员安排生效时间。安装失败时还原本次替换的目录，服务未核实前显示等待生效。保留备份供管理员排查启动失败。不要把磁盘版本当作运行状态。