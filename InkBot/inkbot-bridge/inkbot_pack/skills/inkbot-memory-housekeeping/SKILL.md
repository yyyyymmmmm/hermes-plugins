---
name: inkbot-memory-housekeeping
description: 在指定范围检查重复、冲突和过期信息；不存在按来源核验、按条删除或合并记忆的完整接口。
description_en: "Check memories for duplicates, conflicts and staleness."
version: "0.1.0"
title_zh: "记忆整理"
title_en: "Memory Housekeeping"
detail_zh: "检查重复、冲突与过期记忆。"
detail_en: "Check memories for duplicates, conflicts and staleness."
---

# 记忆整理

1. 明确来源与范围，只读列出重复、冲突、过期候选及理由，先给用户看，不直接改。
2. 不存在按条删除/合并记忆的接口，不要编造查询/写入接口。Hermes 内置记忆（`$HERMES_HOME/memories/MEMORY.md`、`USER.md`）与工作区文档只能按文件实际内容编辑目标段落，改前备份、改后回读。
3. 未经授权不在不同来源之间复制内容；定时任务只处理事先授权的范围。无法核验的来源明说，不声称已合并或已清理。
