# Hermes Plugins

面向 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 的 **插件资源库**。

本仓库首页只做索引：收录插件、安装说明、配置样例与排障笔记。后续会持续充实。

## 目录索引

| 目录 / 条目 | 说明 | 状态 |
|---|---|---|
| （待充实） | 自研或整理过的 Hermes 插件将放在独立子目录 | 空 |

### 外部推荐（暂索引）

| 插件 | 说明 | 链接 |
|---|---|---|
| hermes-auto-titler | 会话自动标题；本机科学命名配置说明另见 guide 仓库 | [上游](https://github.com/Vocllum/hermes-auto-titler) · [使用说明](https://github.com/yyyyymmmmm/hermes-auto-titler-guide) |

## 使用方式（概览）

1. 浏览索引找到插件  
2. 进入对应目录阅读安装与配置说明  
3. 用 Hermes 安装，例如：

```bash
hermes plugins install <git-url-or-catalog-name> --enable
hermes gateway restart   # 升级/更换 hook 插件后建议重启
```

本机常见路径：

```text
~/.hermes/plugins/
```

## 贡献约定（草案）

- 每个插件一个独立文件夹  
- 至少包含：`plugin.yaml`（或清晰安装说明）、`README.md`  
- 写明兼容的 Hermes 版本  
- 不要提交 API key / `.env` / 私人配置

## 相关仓库

- Skill 资源库：https://github.com/yyyyymmmmm/hermes-skills  
- Auto Titler 使用说明：https://github.com/yyyyymmmmm/hermes-auto-titler-guide  
- 有天 App：https://github.com/yyyyymmmmm/oneday-app  

---

维护者：[@yyyyymmmmm](https://github.com/yyyyymmmmm)（Inkroot）
