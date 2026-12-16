# 阅读、重组和填写现有 PDF

仅选用当前可访问的工具。先检查文件、页数、文本层、加密状态和签名，保留原件。密码保护的文件只使用用户有权提供的密码。无法打开或识别时说明具体原因，不猜测缺页内容。签名文件改动可能影响签名有效性，保留签名原件并明确标记修改副本。

## 读取与重组

| 目标 | 可用方法 |
|---|---|
| 读取文字 | PDF 阅读工具、pypdf 或 `pdftotext`。要定位文字可用 `pdftotext -bbox-layout`，注意多栏阅读顺序 |
| 扫描件 | 已有 OCR 或逐页预览。金额、姓名、日期和表格列需与原图复核。无法识别的区域明确标出 |
| 查看页面 | `pdftoppm -png -r 150 输入.pdf page`，按需用 `-f N -l M` 选页，细节可提高分辨率 |
| 提取图片 | 已有 `pdfimages` 时先 `-list` 查尺寸，再 `-all` 提取到独立目录。内嵌图不一定等于整页显示效果 |
| 合并、拆分、旋转 | 已有 PDF 工具或 pypdf。简单页面可用 `pdfunite`、`pdfseparate`。先核用户页码、印刷页码和从零开始的下标 |

例如有 pypdf 且仅需从普通 PDF 抽出第 2 至 5 页时，可在新文件中保留原顺序。

```python
from pypdf import PdfReader, PdfWriter
reader = PdfReader("输入.pdf")
if len(reader.pages) < 5:
    raise ValueError("输入不足五页")
writer = PdfWriter()
writer.append(reader, pages=(1, 5))
with open("第2至5页.pdf", "xb") as stream:
    writer.write(stream)
assert len(PdfReader("第2至5页.pdf").pages) == 4
```

重开后核对页数、顺序、旋转、裁切框和首尾内容。含书签、表单、附件、批注或链接时须单独确认保留情况。合并表单尤其要检查重名字段。

## 可填写表单

先同时查看 `/AcroForm/Fields` 字段树和各页 `/Widget` 注释。以现有 pypdf 为例，可只读列出两类信息。

```python
from pypdf import PdfReader
reader = PdfReader("表单.pdf")
fields = reader.get_fields() or {}
widgets = []
for number, page in enumerate(reader.pages, 1):
    for ref in page.get("/Annots") or []:
        item = ref.get_object()
        if item.get("/Subtype") == "/Widget":
            widgets.append((number, item))
```

1. 顺 `/Parent` 与 `/Kids` 查字段的全名、类型、只读标志和选项。字段缺失时先查是否为子部件、同名字段或不支持的动态表单。不要批量重挂孤立部件或把子项提升到根字段。
2. 只填用户提供的值。复选框查看各自的导出状态，`/Off` 通常表示未勾选。单选组使用实际选项值，不能统一写成 `/Yes`。避免覆盖已有预填内容。
3. 在副本中使用支持当前表单的编辑器。可用 pypdf 时先克隆完整文档，按当前版本支持的参数更新相应字段，注意外观流和 `NeedAppearances`。保留交互性，只有用户要求静态版本时才处理压平。
4. **重新打开产物**。核对字段树的 `/V` 和部件继承的有效值、按钮的 `/AS`、正常外观 `/AP/N` 及页面实际显示。确认无重复子项。压平时特别检查单选组和缺失外观流的按钮，确保各值真实显示且预期移除的控件已移除。

## 平面表单

无可填写字段时，可按标签或扫描图定位。核实页面旋转、裁切框和坐标原点，把图像像素换算成页面单位。用已有绘图能力做同尺寸透明覆盖层，再按页叠加，例如 pypdf 的 `page.merge_page(overlay_page)`。逐页预览对齐、字号和溢出。没有预览能力时提供字段清单或标注未核验的草稿，不能保证填写位置正确。
