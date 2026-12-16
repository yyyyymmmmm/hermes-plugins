---
name: inkbot-apple-health
description: 经 device_health 读取用户在设置›设备访问中授权的苹果健康汇总，用户问步数、睡眠、心率与锻炼时用。
description_en: "Read authorised health summaries via device_health."
version: "0.1.0"
title_zh: "苹果健康"
title_en: "Apple Health"
detail_zh: "经 device_health 读取已授权的健康汇总。"
detail_en: "Read authorised health summaries via device_health."
---

# 苹果健康

## 触发边界

- 适用：用户问自己的步数、心率、睡眠、锻炼等苹果健康数据，或要一段时间内的趋势汇总。
- 不适用：根据数据判断得了什么病、要不要吃药/就医（见红线）；没有 iPhone/Apple Watch 来源的数据。

## 依赖与开通条件

唯一读取路径是手机互联插件的 `device_health` 工具。用户需先在 InkBot **设置 › 设备访问** 中开启要分享的健康类别；未开启的类别工具会报 off，锁屏时无法读取。

1. 先调 `device_health(action="types")` 看已开启的类别，再按问题选类别查询，不要一次拉全部类别。
2. `device_health(action="summary", start=…, end=…, metrics=[…])` 读汇总：单次范围最长 31 天。返回的是聚合结果（总量/按日、平均/最小/最大/最新、睡眠夜次、锻炼记录），**没有原始逐点采样**，不要承诺逐点心率或睡眠分期时间线。
3. 工具不可用或类别未开启时明说「现在读不到你的苹果健康数据」，请用户到设置 › 设备访问开启对应类别；不许凭记忆或常识编造数字。不要引导用户接 HealthKit MCP 或导出文件——本技能不走那些路径。

## 数据口径

- 计数类（步数、能量）看 total 与 by_day；测量类（心率、体重、血氧）看 average/min/max/latest；睡眠看 nights 的 asleep_hours 与 stages_hours；锻炼看 workouts 列表。
- 返回里的 `no_data` 是该时段无记录，`off` 是未授权类别，`trimmed/left_out` 是结果被截断——结论里要交代这些缺口，不把部分数据当完整数据。
- 相对时间（「上周」「最近一个月」）换算成明确起止日期；范围超过 31 天分段查询再合并口径。

## 输出规范

- 用人话给结论：数值 + 单位 + 时间范围 + 与平时的对比；不甩内部字段名，不画假图表。
- 趋势给对比口径（如近 7 天 vs 前 7 天均值），只描述数据变化，不解释身体原因。

## 红线

- **不做诊断、不给医疗建议**：数值明显异常时只说一句「这个数值偏离常见范围，建议咨询医生」。
- **绝不编造**：没读到的数据、缺失的日期、未开启的类别，一律如实说没有。
- 健康数据属敏感信息：不外发、不写入普通文件、不进长期记忆。

## 自检清单

- [ ] 先查了 types，只查问题需要的类别与范围（≤31 天）
- [ ] 每个数字来自 device_health 真实返回，带单位、时段与缺口说明
- [ ] 没有承诺原始采样，没有诊断与医疗建议
