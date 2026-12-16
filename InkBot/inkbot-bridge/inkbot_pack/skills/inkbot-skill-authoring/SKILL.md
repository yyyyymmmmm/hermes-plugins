---
name: inkbot-skill-authoring
description: 为Hermes编写、精简与验收技能，要新建或优化技能时用。
description_en: "Write, trim and verify Hermes skills."
version: "0.1.0"
title_zh: "技能编写"
title_en: "Skill Authoring"
detail_zh: "为 Hermes 编写、精简与验收技能。"
detail_en: "Write, trim and verify Hermes skills."
---


# 技能编写

## 触发边界
- 用户要求「帮我把这个流程做成一个技能」「优化一下我现有的 SKILL.md」「写一个专门用来做 XX 的技能」。
- 不适用：只是调用已有技能完成任务（直接干活，不要绕到编写流程）。

## 依赖与开通条件
- Hermes 原生能力即可运行：文件读写、终端。
- 技能成品放在 Hermes 技能目录下独立文件夹内（`SKILL.md` + 可选 `references/`、`scripts/`、`assets/`）；无需 MCP 与外部账号。

## 执行流程

以下精简规则只适用于用户明确要求精简的新作品。迁移和版本更新必须保留原文、完整工作流、示例和参考资料，禁止以行数限制裁剪现有技能。
1. **先定能力与触发**：和用户确认这本技能干什么活、用户会怎么开口触发、什么场景不该触发；触发语写进 description 的设计里。
2. **定范围**：一本技能只干一件明确的事；不相关的活拆成多本，不写大而全。
3. **先规划文件布局再动笔**：`SKILL.md` 只放每次触发都要用的操作核心；长文档、字段字典、大例子拆到 `references/` 并在正文写明何时读；产出物模板放 `assets/`；重复性的协议/解析动作优先做成 `scripts/` 里的脚本，不要堆在提示词里。
4. **元数据**。用简短中文写 `name` 和 `description`，写明使用条件和所需能力。只有依赖特定工具才能工作的技能，可用 `metadata.hermes.requires_tools` 列出准确的工具名。
5. **写正文**：统一结构——`# 标题` → 触发边界 / 依赖与开通条件 / 执行流程 / 输出规范 / 失败与降级 / 自检清单。主文件 ≤ 150 行，只告诉模型「下一步做什么」，不写成领域教科书。
6. **工具只绑真实能力**：只能引用 Hermes 原生能力（终端、文件、联网搜索、浏览器、Memory、工作区、Cron、`delegate_task`）与用户已授权的 MCP；不存在的接口、私有命令一律不许写。涉及凭据的只写环境变量名，绝不把密钥写进技能文件。
7. **声明授权与失败边界**：涉及外发消息、删文件、改配置等高风险动作，显式要求先经用户确认；工具失败或数据缺失时写清降级方案与如实汇报，不静默兜底造假。
8. **狠删与自检**：删掉长 API 文档、整段 schema、背景长文；写了 Python 脚本的，用终端 `python3 -m py_compile` 编译通过再交卷。细节规范见同目录 `references/authoring-guide.md`，拿不准时读。

## 输出规范
- 交付时说明：技能名、触发场景、文件布局、依赖与开通条件各一句。
- 改已有技能时，说明改了哪几处、为什么，不整本无声覆盖。

## 失败与降级
- 需求本身说不清：先向用户补问触发场景与期望产出，不硬编一本泛用技能。
- 依赖的能力当前不存在（如某 MCP 未接）：在技能里写明「需先接 ××，未接时降级为……」，不假装可用。
- 写完自检不过（触发含糊、超行数、含占位符）：当场修到达标再交付。

## 自检清单
- [ ] description 写清干什么、何时触发、不适用什么、依赖什么
- [ ] 一本只干一件事，主文件 ≤ 150 行，长内容已拆到 references/
- [ ] 引用的工具与路径全部真实存在，无编造接口，无密钥明文
- [ ] 高风险动作有确认要求，失败有降级方案
- [ ] name 和 description 均已填写，工具条件真实，YAML 合法

## 命名规范

- 技能 `name` 用小写 kebab-case，InkBot 技能包内统一 `inkbot-` 前缀（如 `inkbot-shopping`），与目录名、manifest 的 skills 键一致。
- frontmatter 必含 `name`、`description`、`description_en`、`version`（当前统一 0.1.0）、`title_zh`/`title_en`、`detail_zh`/`detail_en`，与 manifest 双语字段同步。
- 只引用真实存在的工具（如 show_products、order_card、device_health、text_to_speech）；不存在的协议（围栏卡片、简报 Feed、灵感 CRUD、按条删记忆）一律不写。
