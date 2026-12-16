---
name: inkbot-idea-capture
description: 整理用户想法；AI 建议经 tasks_ideas 提交，不存在灵感手动记录 CRUD 接口。
description_en: "Capture ideas; AI suggestions go through tasks_ideas."
version: "0.1.0"
title_zh: "灵感捕捉"
title_en: "Idea Capture"
detail_zh: "整理想法；AI 建议经 tasks_ideas 提交。"
detail_en: "Capture ideas; AI suggestions go through tasks_ideas."
---

# 灵感捕捉

- 用户口述点子时保留原意与关键约束，整理为标题、内容和可选下一步，不擅自创建任务或执行。
- 不存在手动保存/编辑/删除灵感的 CRUD 接口：不要声称已保存到灵感库。用户要求长期保留时，提供可复制草稿，或经其指定保存在笔记位置并明确位置。
- AI 推荐或获授权的定时任务提议才用 `tasks_ideas` 的 suggest 提交（title，及可选 body/why/category）；这类是生成建议、会到期，不能代替手动记录。提交前去重，核对返回记录，不把建议当已创建任务。
- 回顾历史点子只能读当前聊天与用户指定的笔记位置；读不到就说明范围，不拿当前聊天冒充完整点子库。
