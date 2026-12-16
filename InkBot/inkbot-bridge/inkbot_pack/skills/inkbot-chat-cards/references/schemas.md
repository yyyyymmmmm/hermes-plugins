# InkBot聊天卡片参数

下面九个 JSON 对象分别是 `可选展示协议` 的调用参数。商品和购物车共用 `kind` 值 `product`。文件依赖真实登记结果，见文末。发送时只把工具返回的 `fence` 原样写入最终回复。

**示例中的地点、坐标、日期、价格、库存和网址均为演示数据。** 实际发卡前，用用户提供的资料或已核实的查询结果替换。不要将占位网址、估算坐标或猜测价格当成真实结果。无法核实的可选字段省略。

## 通用字段

| 字段 | 规则 |
| --- | --- |
| `id` | 必填，1 至 128 个字符的字符串。每张卡独立，同一段文字内重复的 ID 只保留第一张 |
| `kind` | 必填，使用下文的小写值。购物车没有独立的 `cart` 类型 |
| `title` | 建议在顶层填写简短标题。信函主题、酒店名称另有专用字段 |
| `data` | 必填 JSON 对象。整张卡序列化后最多 64 KiB。禁止嵌入脚本和 HTML 数据链接 |

- 整卡可附 `data.url`。链接使用完整的 HTTP 或 HTTPS 网址，优先 HTTPS，不含账号、密码、空格、反斜杠或控制字符。不要把访问票据放进卡片。
- 图片应使用可直接访问的 HTTPS 域名地址。客户端不会自动加载 IP 地址、localhost 或 .local 主机的缩略图。不要把本机路径当图片链接。
- 工具只校验基本结构和安全限制，发送前还要核实各字段能表达用户所需的信息。普通文字行可用 `title` 和 `subtitle`，也支持 `name` 或 `text` 作标题、`detail` 作说明。要展示地图、价格、时间等专门信息，按下方格式填写。

## 清单与快捷回复

`rows` 至少一行。普通说明省略行类型。链接行用 `kind` 值 `link` 和 `url`，无有效链接时只显示文字。回复行用 `reply` 和 `send_text`，后者缺省时填入行标题。回复只填入聊天草稿，用户可先编辑再发送。

```json
{
  "id": "example-list",
  "kind": "list",
  "title": "示例 · 出发前检查",
  "data": {
    "rows": [
      {"title": "带上证件", "subtitle": "核对证件有效期"},
      {"kind": "link", "title": "查看场馆说明", "url": "https://example.com/visit"},
      {"kind": "reply", "title": "改为下午出发", "subtitle": "重新安排集合时间", "send_text": "请按下午出发重新安排路线"}
    ]
  }
}
```

## 地图与地点

在 `places` 中填写地点名称和可选地址。纬度 `lat` 在 −90 至 90 之间，经度 `lng` 在 −180 至 180 之间。缺少有效坐标的地点只保留文字。地图起初折叠，用户可展开查看。可选的 `route` 是按行进顺序排列的完整轨迹，至少两个有效点。任一点无效则整条轨迹不绘制。若只知道起终点，省略轨迹，不编造导航路线。

```json
{
  "id": "example-map",
  "kind": "map",
  "title": "示例 · 公园集合点",
  "data": {
    "places": [
      {"name": "南门", "address": "游客中心旁", "lat": 31.2301, "lng": 121.4732},
      {"name": "观景台", "address": "步道北端", "lat": 31.2323, "lng": 121.4748}
    ],
    "route": [
      {"lat": 31.2301, "lng": 121.4732},
      {"lat": 31.2313, "lng": 121.4741},
      {"lat": 31.2323, "lng": 121.4748}
    ]
  }
}
```

## 日程

一天一张卡，标题带日期，`events` 按时间排列。时间用当地的 24 小时制，必要时标明时区。无准确时间时只写事项和地点。确认当天无安排才传空数组。以下 `is_sample` 为真会显示示例标记，真实日程省略它。展示日程不会写入日历。

```json
{
  "id": "example-schedule",
  "kind": "schedule",
  "title": "示例 · 3 月 12 日行程",
  "data": {
    "date": "2027-03-12",
    "is_sample": true,
    "events": [
      {"start": "09:00", "end": "09:15", "title": "集合", "location": "公园南门"},
      {"start": "10:00", "end": "10:30", "title": "合影", "location": "观景台"}
    ]
  }
}
```

## 信函和简报

`subject` 为主题，省略时沿用卡片标题。把全文写在 `body` 中，段落用 JSON 换行。称呼、落款和日期分别放入对应字段。聊天中显示预览，展开后阅读完整内容。

```json
{
  "id": "example-letter",
  "kind": "letter",
  "title": "示例 · 春游邀请函",
  "data": {
    "subject": "示例 · 春游邀请函",
    "salutation": "大家好，",
    "body": "周五我们一起去公园散步。\\n请在上午九点前到南门集合，记得带水。",
    "signoff": "活动小组",
    "date": "2027-03-10"
  }
}
```

## 图片候选

`image_urls` 提供一至四个可访问的图片地址，`allow_multiple` 控制是否可多选。可在 `items` 按相同次序提供标题和说明。遇到无效链接时，客户端可能只保留文字，以免图片编号错位。选中编号后仍需用户确认发送。

```json
{
  "id": "example-images",
  "kind": "image_pick",
  "title": "示例 · 选择邀请函封面",
  "data": {
    "image_urls": ["https://example.com/garden.jpg", "https://example.com/lake.jpg"],
    "allow_multiple": true,
    "items": [{"title": "花园小径"}, {"title": "湖边步道"}]
  }
}
```

## 商品

`items` 中每件商品提供独立 ID 和名称。价格带币种，规格、商家、缩略图和商品链接按可核实的数据填写。每项的 `url` 用于查看该商品。

```json
{
  "id": "example-product",
  "kind": "product",
  "title": "示例 · 户外水杯",
  "data": {
    "items": [
      {"id": "cup-a", "name": "轻量水杯", "spec": "500 mL", "merchant": "示例户外店", "price": "¥39.00", "image_url": "https://example.com/cup.jpg", "url": "https://example.com/products/cup-a"}
    ]
  }
}
```

## 购物车

仍用 `product`，把商品放在 `lines` 各行的 `product` 对象中，数量 `quantity` 与同一行的 `product` 并列。仅在数量明确时传正整数。整车合计用 `total_price`，仅在有对应的实际购物车链接时附 `checkout_url`。点击「查看购物车」只会打开页面。发卡不会修改购物车、提交订单或支付。

```json
{
  "id": "example-cart",
  "kind": "product",
  "title": "示例 · 春游购物车",
  "data": {
    "lines": [
      {"product": {"id": "cup-a", "name": "轻量水杯", "spec": "500 mL", "merchant": "示例户外店", "price": "¥39.00"}, "quantity": 2},
      {"product": {"id": "bag-b", "name": "收纳袋", "price": "¥12.00"}, "quantity": 1}
    ],
    "total_price": "¥90.00",
    "checkout_url": "https://example.com/cart"
  }
}
```

## 酒店

`name` 是实际显示的酒店名称。可提供 `image_url`、`rating`、`location`，用 `stay` 表示入住和退房日期。每个房型的 `total_price` 是整个入住区间的总价，不能用单晚价格代替。取消条件以预订页面为准。

```json
{
  "id": "example-hotel",
  "kind": "hotel",
  "title": "示例 · 公园酒店",
  "data": {
    "name": "示例公园酒店",
    "image_url": "https://example.com/hotel.jpg",
    "rating": 4.6,
    "location": "公园南门附近",
    "stay": {"check_in": "2027-03-11", "check_out": "2027-03-13"},
    "rooms": [
      {"name": "庭院双床房", "bed": "两张单人床", "cancellation": "3 月 10 日 18:00 前可免费取消", "total_price": "¥980.00"}
    ]
  }
}
```

## 航班

`flights` 每项代表一个候选航班。起降时间以各机场当地时间为准，跨日时注明日期变化。票价写明币种，余票和经停仅在查询结果确认后填写。用户可选中航班填入回复草稿，选中不会购票。

```json
{
  "id": "example-flight",
  "kind": "flight",
  "title": "示例 · 3 月 11 日上海到北京",
  "data": {
    "flights": [
      {"airline": "示例航空", "flight_number": "XX1001", "depart_time": "08:00", "arrive_time": "10:25", "route": "上海虹桥 → 北京首都", "stops": "直飞", "price": "¥680.00", "seats_left": "余 3 席"}
    ]
  }
}
```

## 文件交付

新文件先调用 `可选文件登记协议(path)`。确认返回 `delivered` 为真后，用本次结果中的 `sha256` 和 `file_name` 组装文件卡。已有文件可用 `已授权的交付记录查询接口` 查找并复用已核验的登记信息。

```text
可选展示协议(
  id="file-" + result.sha256,
  kind="file",
  title=result.file_name,
  data={"delivery_id": result.sha256, "name": result.file_name}
)
```

`delivery_id` 使用登记返回的 64 位小写十六进制 SHA-256。实际预览和下载取决于文件记录和访问权限。不要编造 ID、用服务器路径冒充下载链接，或将文件登记成功说成用户已经下载。
