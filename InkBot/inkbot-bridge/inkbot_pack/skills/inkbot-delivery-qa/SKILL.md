---
name: inkbot-delivery-qa
description: 创建、读取、编辑、转换与检查 Word、Markdown、PDF、PowerPoint、Excel 和 CSV/TSV 文件，按需交付 InkBot 附件。支持文档排版、PDF 合并拆分与填表、幻灯片制作、表格清洗和公式核对。
description_en: "Create, edit, convert and check documents, spreadsheets and decks; deliver attachments."
version: "0.1.0"
title_zh: "文件制作与交付"
title_en: "Documents & Delivery"
detail_zh: "创建、编辑、转换与检查文档、表格和演示，并交付附件。"
detail_en: "Create, edit, convert and check documents, spreadsheets and decks; deliver attachments."
---

# 文件制作与交付

先区分读取、修改和交付。只问文件内容时直接回答，只要检查时报告问题和位置。用户要成品时再制作并交付，普通聊天无需生成文件。

## 按任务选择资料

先看本次会话能用的技能和工具。Office 文件可复用 Hermes 的 `microsoft-office`，PDF 可复用 `pdf`。仅在确有帮助且已提供时调用。缺少原生技能时使用已有文件工具或本地库，不自动安装依赖，不把材料上传到外部转换服务。按需读取下表中的相对路径，无需加载全套资料。

| 任务 | 参考 |
|---|---|
| Word、DOCX、DOTX | [新建与排版](references/word.md) · [修改、修订和批注](references/word-editing.md) |
| Markdown、README、纪要 | [写作和格式检查](references/markdown.md) |
| PDF | [制作与导出](references/pdf.md) · [阅读、重组和填表](references/pdf-existing.md) · [印刷版式](references/pdf-layout.md) |
| PPTX、课件、汇报 | [演示文稿](references/presentation.md) · [配图](references/images.md) |
| XLSX、XLSM、CSV、TSV | [清洗、公式与重算](references/spreadsheet.md) · [版式与财务模型](references/layout-finance.md) |
| 多格式共用 | [文案和来源](references/structure.md) · [图表](references/charts.md) |

## 制作和验收

1. 按用户指定的格式、模板、语言和内容处理。编辑已有文件先留原件，在副本上改动。把脚本、转换中间件和预览图与成品分开，避免重名覆盖。保留可供下次修订的源稿时遵守当前工作区的文件保留要求。
2. **重新打开最终文件**，查格式、章节、页数或记录数、关键数据和用户指定的改动。检查乱码、截断、断链和误留的占位内容。HTML 还要检查编码、资源和链接，条件允许时在目标视口预览。发现实际错误先修复再检查。
3. **检查用户将看到的效果**。分页文件有预览能力时逐页查看最终版本，检查裁切、空白页、重叠、缺字和缺图。可用时用 LibreOffice 在独立目录把 Office 副本转成 PDF，再用已有 PDF 渲染器看图。无预览时改查文本和结构，说明未做视觉检查。没有实际重算、预览或核对的内容不得宣称已验证。
4. 无法生成目标格式时，说明具体限制，可提供有用的文本、页纲、HTML 源稿或数据摘录并标明实际格式。不得改扩展名充当转换，损坏文件不作为成品交付。

## 在当前聊天交付

只发送用户要的成品。在 InkBot 中按实际开放的工具选择方式。

- **真实交付机制是 `MEDIA:` 行**：成品文件保存在网关机器上，在回复中单独一行写 `MEDIA:/绝对路径/文件.ext`，InkBot 应用会把该文件作为附件发进聊天。每个文件一行、只发一次；路径必须是真实存在的成品文件，扩展名与实际格式一致。定时任务的回复同样用 MEDIA: 行交付，应用会把附件带进结果消息。
- 不要自造下载链接、附件标识或卡片围栏来代替 MEDIA:；相对路径、不存在的路径、把 MEDIA: 写进句子中间都不会成为附件。
- 文件不在网关上（在用户设备或外部服务里）时，先经用户同意取到网关再用 MEDIA: 交付；取不到就说明文件尚未发送，并提供可复制的内容或摘要。

回复简要说明结果和影响使用的限制。按需给出页数、记录数或公式核对情况，无需逐条复述操作过程。
