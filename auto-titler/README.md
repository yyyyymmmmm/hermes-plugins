# Hermes Auto Titler 使用说明（科学命名配置）

面向 [Hermes Agent](https://github.com/NousResearch/hermes-agent) 的会话自动标题插件  
上游项目：[Vocllum/hermes-auto-titler](https://github.com/Vocllum/hermes-auto-titler)

本文记录的是 **本机实测可用** 的安装、配置与排障方式，目标标题格式：

```text
一级分类｜二级分类｜YY-MM-DD｜HH-MM
```

示例：

```text
有天｜原生验收｜26-12-14｜02-50
```

---

## 1. 插件做什么

`hermes-auto-titler` 会在会话生命周期里维护标题：

1. 新会话开始时（`first_title_mode: plugin`）尽快评估并生成标题  
2. 每隔若干完整对话轮次检查主题是否漂移  
3. 会话关闭时不立刻调模型，而是把“待补标题”意图存起来，由后台继续补做  
4. **永不覆盖** 用户手动改过的标题（`title_source=user`）  
5. 标题撞名时自动加后缀，例如：`…… (2)`

它**不是**严格模板引擎：自定义格式通过提示词约束模型，日期/分钟可能偶尔不准。

---

## 2. 版本要求（重要）

| 项目 | 建议 |
|---|---|
| Hermes | **1.0.x**（本机验证：`1.0.3`） |
| 插件 | **0.3.2.1 或更高** |
| Python | ≥ 3.11 |

> 官方插件目录目前可能仍钉在 `0.3.1`。  
> `0.3.1` 在 Hermes 1.0 上会报错：  
> `_SessionDB has no attribute 'TITLE_SOURCE_USER'`  
> **请直接安装 git 上的 `v0.3.2.1`。**

---

## 3. 安装

### 推荐：安装已验证的 0.3.2.1

```bash
hermes plugins install https://github.com/Vocllum/hermes-auto-titler \
  --ref 197240312f8c4d4b42ae1068a727789bf2a28474 \
  --force --enable --yes-deps
```

### 不推荐（容易装到旧版）

```bash
# 目录钉死版本时可能仍是 0.3.1
hermes plugins install hermes-auto-titler --enable --yes-deps
```

安装后确认：

```bash
hermes plugins show hermes-auto-titler
# 应看到：hermes-auto-titler v0.3.2.1
```

**安装或升级后必须重启网关 / Desktop**，否则进程里可能还跑旧代码：

```bash
hermes gateway restart
# 或完全退出并重开 Hermes Desktop
```

---

## 4. 本机推荐配置（科学命名）

### 4.1 宿主授权（必须）

让插件借用 Hermes 的 `title_generation` 辅助任务：

```bash
hermes config set plugins.entries.hermes-auto-titler.llm.allow_task_override true
```

### 4.2 首标题交给插件，并关掉内置抢跑

```bash
hermes config set plugins.entries.hermes-auto-titler.settings.first_title_mode plugin
hermes config set auxiliary.title_generation.enabled false
```

说明：

- `first_title_mode=plugin`：插件从第 1 轮就开始评估  
- 关掉内置标题：避免 Hermes 先写出普通句子标题，把格式冲掉  
- 插件仍可通过 `allow_task_override` 调用标题模型

### 4.3 命名风格与节奏

```bash
hermes config set plugins.entries.hermes-auto-titler.settings.strategy conservative
hermes config set plugins.entries.hermes-auto-titler.settings.title_style concise
hermes config set plugins.entries.hermes-auto-titler.settings.rename_confirmations 1
hermes config set plugins.entries.hermes-auto-titler.settings.max_renames_per_session 3
```

### 4.4 自定义格式提示词

把下面内容写入：

`plugins.entries.hermes-auto-titler.settings.custom_instructions`

以及（可选同步）

`~/.hermes/plugins/hermes-auto-titler/config.yaml`

```text
标题必须严格使用四段全角分隔格式：一级分类｜二级分类｜YY-MM-DD｜HH-MM
示例结构：有天｜原生验收｜26-12-14｜02-56
规则：
1) 一级分类=稳定项目/产品/领域名；二级分类=本次具体任务或子主题，尽量短。
2) 第三、四段必须是中国时区 Asia/Shanghai 的当前真实日期与分钟。参考当前时刻约 26-12-14｜02-56。禁止编造无关历史日期（如 07-17、00-00 这种占位时间）。
3) 只用全角分隔符｜，不要用英文 |、不要加引号、不要句号。
4) 不要自行添加重名后缀；若撞名，由系统处理。
5) 不要把密码、密钥、身份证等敏感信息写进标题。
```

也可用命令查看当前值：

```bash
hermes config get plugins.entries.hermes-auto-titler.settings.custom_instructions
```

> 提示词里的“当前时刻”会过期。若日期经常乱填，更新这段参考时间，或在会话里执行 `/autotitler rename-now`。

---

## 5. 工作流程（插件内部逻辑）

```text
发消息
  → pre_llm_call
      · plugin 模式且无标题时：提交后台评估（eager）
  → 正常对话
  → on_session_end
      · 计完整前台轮次
      · 到点再评估 / 覆盖 eager 初稿
  → 后台线程调标题模型并写库
  → 关闭 / finalize
      · 不在这里调模型（最多等约 100ms）
      · 持久化 finalize intent，后续进程补做
```

因此：

- **Desktop / 长驻网关** 最稳  
- 很快退出的一次性 CLI（`-Q` / oneshot）可能来不及写完标题

---

## 6. 日常使用

### 正常自动命名

1. 确认插件已启用、版本 ≥ 0.3.2.1  
2. 确认内置标题关闭、`first_title_mode=plugin`  
3. **新开会话**（旧会话不一定会立刻改）  
4. 正常聊 1 轮  
5. 等几秒到几十秒，看侧边栏标题

### 常用命令

在会话里：

```text
/autotitler status
/autotitler rename-now
/autotitler config first_title_mode
/autotitler retitle-all --dry-run
```

说明：

- `rename-now`：立即重生成，跳过复审门  
- `retitle-all --dry-run`：只预览，不改数据  
- 去掉 `--dry-run` 才会批量改自动标题；**不会改用户手改标题**

### 手动改名优先

你手动改过的标题不会被插件覆盖。  
想重新自动命名：先确认来源，或用 `rename-now`。

---

## 7. 重名规则

插件遇到唯一性冲突时，会尝试加后缀，例如：

```text
有天｜原生验收｜26-12-14｜02-50
有天｜原生验收｜26-12-14｜02-50 (2)
```

注意：后缀形式是宿主/插件实现的 ` (2)`，不一定是 `二级分类（1）`。

精确到分钟后，日常撞名概率很低；一旦撞名也不会清掉别的会话标题（相对安全）。

---

## 8. 隐私与费用

启用后，插件会把部分对话片段发给标题模型（Opening / Sampled / Recent 等）。

- 默认走 Hermes `title_generation` 辅助通道  
- 会计入对应 provider 用量与费用  
- 不要把密钥、密码、证件号等写进会进标题上下文的内容

---

## 9. 排障清单

| 现象 | 处理 |
|---|---|
| 标题仍是普通中文句子 | 关掉内置：`auxiliary.title_generation.enabled=false`，并设 `first_title_mode=plugin`，然后重启 |
| 完全没有标题 | 看日志是否有 `TITLE_SOURCE_USER`；若有，升级到 0.3.2.1 并 `hermes gateway restart` |
| 升级后仍报旧错 | Desktop/网关进程未换新代码，必须重启 |
| 格式对但日期乱 | 更新 `custom_instructions` 中的当前时刻参考，或 `/autotitler rename-now` |
| CLI 很快退出无标题 | 改用 Desktop，或保持进程多等一会儿 |
| 想确认插件是否触发 | 查日志：`eager evaluation` / `renamed ->` |

日志位置（本机）：

```text
~/.hermes/logs/agent.log
~/.hermes/logs/errors.log
~/.hermes/logs/gateway.error.log
```

快速检索：

```bash
rg -n 'auto-titler|eager evaluation|renamed ->|TITLE_SOURCE_USER' ~/.hermes/logs/agent.log | tail -40
```

---

## 10. 本机已验证结果（2026-12-14）

环境：

- macOS + Hermes Agent Desktop / Gateway  
- Hermes `1.0.3`  
- 插件 `0.3.2.1`（git ref `197240312f8c4d4b42ae1068a727789bf2a28474`）

结果：

1. `0.3.1`：后台评估失败（`TITLE_SOURCE_USER`）  
2. 升级并重启后：自动触发 `eager evaluation` 并成功写库  
3. 实测自动标题示例：`有天｜原生验收｜26-07-17｜00-00`（结构正确，时间偶发不准）  
4. 用插件自有 `evaluate()` 路径可稳定写出：`有天｜原生验收｜26-12-14｜02-50`

---

## 11. 一键核对命令

```bash
hermes plugins show hermes-auto-titler | head -20
hermes config get auxiliary.title_generation.enabled
hermes config get plugins.entries.hermes-auto-titler.settings.first_title_mode
hermes config get plugins.entries.hermes-auto-titler.llm.allow_task_override
hermes config get plugins.entries.hermes-auto-titler.settings.custom_instructions
```

期望：

- 版本：`0.3.2.1+`  
- 内置标题：`false`  
- `first_title_mode`：`plugin`  
- `allow_task_override`：`true`  
- `custom_instructions`：含四段 `｜` 格式规则

---

## 12. 相关链接

- 插件仓库：https://github.com/Vocllum/hermes-auto-titler  
- Hermes 文档：https://hermesagent.com/docs/  
- 插件市场条目：https://hermes-agent.nousresearch.com/marketplace/hermes-auto-titler  

---

## 许可证说明

上游插件为 **Apache-2.0**。  
本文档为使用笔记，可自由复制修改；不构成对上游项目的官方文档声明。
