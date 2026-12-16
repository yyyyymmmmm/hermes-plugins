---
name: inkbot-chat-cards
description: 用真实展示工具呈现商品、航班与酒店，其余结果用文字、表格或 MEDIA: 附件。
description_en: "Present products, flights and hotels with native display tools."
version: "0.1.0"
title_zh: "聊天卡片"
title_en: "Chat Cards"
detail_zh: "用原生展示工具呈现商品、航班与酒店。"
detail_en: "Present products, flights and hotels with native display tools."
---

# 聊天卡片

InkBot 没有通用围栏卡片协议，不要手写卡片围栏、不要编造 kind 或展示工具。真实可用的展示只有三个工具：

| 结果 | 工具 | 上限 |
|---|---|---|
| 商品 | `show_products` | 单次 12 件 |
| 航班 | `show_flights` | 单次 12 个 |
| 酒店 | `show_hotels` | 单次 12 个 |

- 只在工具确实开放、字段来自真实核实（价格、币种、图片、来源链接）且用户未要求纯文字时调用；调用后不重复罗列已展示内容。
- 购买/预订走 order_card 流程：用户点 Buy/预订后助手走到结账最后一步发 `order_card`，用户点 Pay 后助手才下单。
- 日程、清单、地图、信函等其它结果用文字、Markdown 表格、已核验链接呈现；文件用单独一行 `MEDIA:/绝对路径` 作为附件交付。
- 工具不可用或调用失败时改用带来源的文字对比，不声称已发卡。
