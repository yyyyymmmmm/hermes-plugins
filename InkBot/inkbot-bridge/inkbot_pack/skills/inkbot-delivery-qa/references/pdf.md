# 制作与导出 PDF

优先沿用能保留原稿布局的导出方式。文档、演示或表格已有源文件时从副本导出。新建时根据可用能力选择下列路线。只有现成 PDF 时看[阅读、重组和填表](pdf-existing.md)。

## 选择制作方式

- 已有 PDF 生成工具或 ReportLab 时，可直接生成。长文用可分页的段落、表格和图片流，固定表单再用坐标定位。注册支持目标文字的本地字体，检查中英文换行、表头重复和图片比例。
- 已有 WeasyPrint 或 Chromium 时，可将 HTML 和打印 CSS 导出为 PDF。HTML 写明语言、字符集和标题。优先内嵌已获授权的图片或随稿保存资源，避免打印时依赖临时网址。保持浏览器安全设置和证书校验。
- 无法渲染时可提供 HTML 或文字稿并说明尚未导出 PDF。修订时先比对成品和最新源稿，避免覆盖后来增加的内容。缺少源稿时如需重建，指出可能丢失的可编辑结构。

## 打印 CSS 示例

按用户纸张和边距调整。避免对跨页长内容统一设置不可分页。

```css
@page { size: A4; margin: 18mm; }
* { box-sizing: border-box; print-color-adjust: exact; }
body { margin: 0; font-family: "Noto Sans CJK SC", sans-serif; }
h1, h2, h3 { break-after: avoid; }
figure, tr { break-inside: avoid; }
thead { display: table-header-group; }
img { max-width: 100%; height: auto; object-fit: contain; }
```

例如当前已装 WeasyPrint 时，在独立输出目录用 `python3 -m weasyprint index.html 成品.pdf`。检查实际文件的分页和字体，不能从 HTML 中的节数推断页数。

## 核验

1. 通过现有 PDF 工具、`pdfinfo` 或 `pypdf.PdfReader` 打开产物，核对页数、纸张、标题和关键文字，按[文案和来源](structure.md)核对章节及数据。扫描件没有文本层时，改用页面预览或可用的 OCR。
2. 有预览能力时按[印刷版式](pdf-layout.md)检查所有页面。例如在独立目录中用 `pdftoppm -png -r 120 成品.pdf page`，或由已有 PyMuPDF 逐页渲染。检查图表边缘、文字裁切、方框字、断行、空白尾页与页码。
3. 检查异常分页符、图片资源路径和字体覆盖。图表缺边时检查是否错误使用了 `cover` 裁切。修复后重新导出并复核，只有文本检查时不要声称已看过页面。
