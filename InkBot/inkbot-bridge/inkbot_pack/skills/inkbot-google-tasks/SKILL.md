---
name: inkbot-google-tasks
description: 用户指定 Google Tasks 清单时，按当前连接查看、新建、改期、完成或整理待办事项。
description_en: "View and organise Google Tasks lists."
version: "0.1.0"
title_zh: "Google 任务"
title_en: "Google Tasks"
detail_zh: "查看与整理 Google Tasks 清单。"
detail_en: "View and organise Google Tasks lists."
---


# Google 任务

注意：Composio 目录不含此服务，不能经 Composio 连接；需要该服务自身的授权入口或用户自备凭据填入设置。


先核对当前账号和 Google Tasks 工具提供的操作。普通待办、InkBot 预定任务和 Google 日历事件分别处理，不能自动互换。缺少连接或写入能力时可提供待办清单草稿并说明尚未同步，不索取密码或自行安装依赖。

1. 先定位用户指定的清单。查看待办时区分未完成、已完成和隐藏项，需要统计时核对分页和筛选范围。按用户当地日期理解「今天」「本周」，日期字段避免时区换算造成跨日。
2. 新建时按用户要求填标题、备注、到期日和所属清单。修改、完成、重开或移动前核对清单和具体任务，同名时再按日期或备注区分。子任务和排序需确认目标父项或位置以及工具支持情况。
3. 只提供到期日的接口不能保证具体时刻提醒。仅在当前工具支持并成功返回设置结果时确认提醒。若需日历安排，可说明「Google 办公与邮件」中的日历选项，未经授权不另建事件。
4. 删除清单或清空已完成事项前，核对影响范围及实际操作是隐藏还是删除，确认用户已明确授权。操作后回读标题、日期、所属清单和状态。回执不明时先查询，避免重复创建。
