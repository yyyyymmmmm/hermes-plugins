---
name: inkbot-forget
description: 按用户要求清理指定记忆，逐项回读并说明无法核验的范围；不存在按条删除的记忆接口。
description_en: "Clean up specified memories and read back each change."
version: "0.1.0"
title_zh: "遗忘清理"
title_en: "Forget & Clean Up"
detail_zh: "按要求清理指定记忆并逐项回读。"
detail_en: "Clean up specified memories and read back each change."
---

# 遗忘清理

1. 确定目标与授权范围，必要时读 [范围清单](references/cleanup-inventory.md)。歧义或可能连带删除先澄清；报告中不重复用户要求遗忘的隐私。
2. 不存在「按记录 ID 删除记忆」的接口，不要编造查询/删除接口或回执。能做的只有：Hermes 原生记忆用当前提供者实际支持的移除操作；工作区文档只编辑目标段落；定时任务、技能与插件记录逐个核对后经用户确认处理。
3. 每处改动后回读核对。无法核验或无法删除的来源（聊天历史、外部服务、备份）逐项明说，不承诺「全部遗忘」，不用空值覆盖冒充删除。
