# Hermes Plugins

面向 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 的 **插件资源库**。

本仓库首页只做索引：收录插件、安装说明、配置样例与排障笔记。后续会持续充实。

## 目录索引

| 目录 | 说明 | 状态 |
|---|---|---|
| [auto-titler/](./auto-titler/) | 会话自动标题（科学命名配置、安装与排障） | 已收录 |
| [InkBot/](./InkBot/) | 任务与设备协作、主动提醒、浏览器接管、Mac 屏幕共享 | 已收录四个插件源码 |

auto-titler 的上游插件本体仍在 [Vocllum/hermes-auto-titler](https://github.com/Vocllum/hermes-auto-titler)；auto-titler 目录放的是**使用说明与本机验证配置**，不是上游源码镜像。

## 使用方式（概览）

1. 浏览上表找到插件  
2. 进入对应目录阅读安装与配置说明  
3. 用 Hermes 安装，例如：

```bash
hermes plugins install https://github.com/Vocllum/hermes-auto-titler \
  --ref 197240312f8c4d4b42ae1068a727789bf2a28474 \
  --force --enable --yes-deps
hermes gateway restart
```

本机常见路径：

```text
~/.hermes/plugins/
```

## 贡献约定（草案）

- 每个插件一个独立文件夹  
- 至少包含清晰的 `README.md`（安装、配置、兼容版本、排障）  
- 若包含自研代码：附 `plugin.yaml`  
- 不要提交 API key / `.env` / 私人配置

## 相关仓库

- Skill 资源库：https://github.com/yyyyymmmmm/hermes-skills  
- 有天 App：https://github.com/yyyyymmmmm/oneday-app  

---

维护者：[@yyyyymmmmm](https://github.com/yyyyymmmmm)（Inkroot）
