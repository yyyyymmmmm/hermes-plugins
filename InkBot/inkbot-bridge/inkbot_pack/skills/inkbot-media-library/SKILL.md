---
name: inkbot-media-library
description: 经 device_photos 按日期、地点、收藏与类型筛选用户手机照片，要找本人照片时用。
description_en: "Filter photos by date, place and favourites via device_photos."
version: "0.1.0"
title_zh: "照片图库"
title_en: "Photo Library"
detail_zh: "经 device_photos 按日期、地点、收藏筛选照片。"
detail_en: "Filter photos by date, place and favourites via device_photos."
---

# 照片图库

## 触发边界
- 适用：找用户本人的照片——「找一下去年在海边拍的那张」「上个月在西安拍的照片」；或回答问题时一张真实照片能佐证。
- 不适用：找网络公开图片（→ `图片搜索`）；识别照片里陌生人的身份（不做）；**按画面内容搜图**（工具不支持，不要承诺能按「海边/证件照」等内容找到）。

## 依赖与开通条件
唯一路径是手机互联插件的 `device_photos` 工具。用户需先在 InkBot **设置 › 设备访问** 中开启照片访问；取回照片文件还需要「发送照片」开关。未开启时明说并请用户去设置开启，不要引导接相册 MCP 或把照片放进工作区目录——本技能不走那些路径。

## 执行流程
1. **先把线索换成可筛条件**：`device_photos(action="search")` 只支持拍摄日期范围（start/end）、地点附近（near 经纬度+半径，坐标须来自真实查询）、收藏（favorites）、类型（photo/video/screenshot/live）与 limit（默认 25，最多 50），按时间倒序返回元数据（id、日期、尺寸、是否收藏、地点），不直接发图。
2. 用户只给内容描述（「海边那张」）时，先问日期或地点线索，用日期/地点收窄；不要假装做过内容检索。候选多时分段查并说明只查到一部分。
3. **取图**：选定候选后 `device_photos(action="get", id=…, max_pixels=…)` 把照片存到网关（保留一天），再用 `MEDIA:/路径` 行把照片发进聊天请用户确认。短名单最多取 5 张。
4. 描述人物只用外貌特征，不给陌生人安名字。

## 输出规范
- 给出照片本身（MEDIA: 附件）+ 拍摄日期、地点一句话说明，请用户确认是不是要找的那张。
- 查不到时说明已查的日期/地点范围，建议补充线索；不许说「你手机里没有这张照片」——内容维度根本没查过。

## 自检清单
- [ ] 只用了日期/地点/收藏/类型筛选，没有承诺按内容找图
- [ ] 照片经 device_photos get 取回并以 MEDIA: 交付，元数据与用户线索对得上
- [ ] 未开启设备访问时已明说并指向设置 › 设备访问
