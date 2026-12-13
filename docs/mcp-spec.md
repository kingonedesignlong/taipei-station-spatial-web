<!-- 匯出自 Claude Doc「台北車站 Spatial Web｜MCP 規格（MVP）」（2026-12-13，rev 19）。最新版以原文件為準：https://claude.ai/artifact/UfJK51qgPNvC1tjpNKXVUH -->

# 台北車站 Spatial Web｜MCP 規格（MVP）

Dec 13, 2026 · @Long

## 摘要

台北車站 MVP 另開一個獨立的「空間導航 MCP」（Hathaway 12/13 已定），用 5 個唯讀 tool 讓 AI 查地點、找周邊、算路線，路線一律由後端演算法算，不讓 AI 猜。

- **放哪裡：** 已定另開，不併入 Seeulair 訪客 MCP。台北車站資料是從官網圖描的、授權暫緩，只能內部用；Seeulair 訪客 MCP 是給展場訪客用的。另開一個 endpoint，但沿用 Seeulair 訪客 MCP 的寫法（`locale` 參數、`view_url` 連結、找不到時退回其他語言）。
- **5 個 tool：** `get_venue`、`search_poi`、`get_poi`、`find_nearby`、`plan_route`。原研究文件的 11 個合併而成，和 MVP 規劃文件一致。
- **沒有即時定位：** 起點用文字或 id 給，例如「M3」「M3 出口」「Exit M3」「高鐵售票處」。後端用別名表解析，對不到或有多個時回傳候選，讓 AI 反問。
- **主要情境一次算完：** `find_nearby` 可以帶 `then_to`，回傳「走去餐廳＋吃完走去高鐵」的總步行時間，AI 不用自己加減。
- **連線：** Streamable HTTP、全唯讀、要金鑰才能用。內部原型不公開網址。

**還要 Hathaway 決定的事：** 目前沒有。待確認事項在最後一節，都不擋 12/28 開始描圖。

本文件依據 2026-12-13 的研究文件與 MVP 規劃文件。所有時間、速度、限制數字都是假設，標為「假設」。

## MCP 放在哪裡

MVP 另開獨立的空間導航 MCP endpoint，不併入 Seeulair 訪客 MCP（Hathaway 2026-12-13 選定）。MVP 規劃文件原本建議併入，但 12/13 決定「從頭建 GeoJSON」和「只做內部原型」之後，兩邊已經不共用資料與存取對象。

| 比較項目 | 併入 Seeulair 訪客 MCP | 另開獨立 endpoint（已選） |
| --- | --- | --- |
| 資料來源 | 要從 Seeulair 後端再接一條到新的 Laravel 空間 API | 直接呼叫新的 Laravel 空間 API，網頁與 MCP 讀同一份 |
| 誰能用 | 訪客 MCP 是給展場訪客的；放進去，未授權的車站圖資會跟著對外 | 可以單獨加金鑰，只給內部測試 |
| AI 選錯 tool | 展品（`list_exhibits`）和車站地點（`search_poi`）並列，AI 容易混用 | 只有車站 tool，名稱不會撞 |
| 用量限制 | 訪客 MCP 全伺服器共用每分鐘上限，車站測試會吃掉展場額度 | 各自計算 |
| 發版節奏 | 車站改版要跟 Seeulair 一起上線 | 各自上線 |
| 使用者要加的連線 | 一個 | 多一個 |
| 維運 | 沿用現有部署 | 多一個服務要監控（可放同一台主機、不同路徑） |

**做法：** 這個 MCP 只是薄薄一層，把 tool 呼叫轉成 Laravel 空間 API 的請求，路徑、搜尋、別名解析都在 Laravel 裡做。網頁地圖用同一組 API，所以網頁和 AI 拿到的路線一定相同。

**沿用 Seeulair 訪客 MCP 的寫法：** `locale` 參數與退回順序、每個地點附 `view_url`、搜尋結果上限與 `narrow_by` 提示、找不到時說找不到。

**以後再合：** 圖資授權拿到、正式上線時，可以在 Seeulair 訪客 MCP 加一個轉接，或在 MCP 目錄同時列兩個。tool 設計時都帶 `venue_id`，之後接商場、機場不用改介面。

**實作語言（待確認）：** Seeulair 訪客 MCP 的參數格式看起來是 Python FastMCP 產生的（推測，未看原始碼）。若團隊熟它，MCP 層用 FastMCP 呼叫 Laravel API；若後端人選只寫 PHP，就用 Laravel 的 MCP 套件。兩者 tool 介面相同。

## MVP 的 5 個 tool

MVP 開 5 個 tool，全部唯讀；原研究文件的 11 個依下表合併。

| 原 tool | MVP 去處 |
| --- | --- |
| `get_venue`、`list_floors` | `get_venue`（含樓層清單） |
| `search_poi`、`get_entrances` | `search_poi`（出入口是 `category=exit`） |
| `get_poi` | `get_poi` |
| `find_nearby` | `find_nearby`（加 `then_to`） |
| `plan_route`、`get_accessible_route`、`estimate_walk_time`、`generate_map_link` | `plan_route`（`accessible=true`；回傳步行時間與 `map_url`） |
| `get_floor_map` | 延後。AI 要看圖時給 `map_url` |

### 共用的地點物件 Place

每個 tool 回傳的地點都是同一個格式。

```json
{
  "id": "tpe.poi.exit-m3",
  "name": "捷運 M3 出口",
  "name_locale": "zh-TW",
  "category": "exit",
  "operator": "metro",
  "floor": { "id": "tpe.f.1f", "label": "1F" },
  "zone": { "id": "tpe.z.1f-hall", "name": "1F 大廳" },
  "paid_area": false,
  "accessible": true,
  "view_url": "https://<web 網域>/p/tpe.poi.exit-m3?lang=zh-TW"
}
```

- `id` 由 GeoJSON 的 `id` 加場域前綴，永不改號；AI 之後的呼叫一律用 id。
- `name_locale` 告訴 AI 實際拿到哪個語言（例如要日文但只有英文）。
- `category` 用 MVP 規劃文件 POI 圖層的值：exit、toilet、accessible\_toilet、ticket、info、aed、gate、platform、food。
- `paid_area` 標出在付費區內（閘門內），路線會用到。

### 1. `get_venue`：場域與樓層

讓 AI 知道有哪些樓層、資料涵蓋到哪、哪些區域還沒做。

輸入：`venue_id`（字串，預設 `taipei-main-station`）、`locale`。

```json
{
  "venue_id": "taipei-main-station",
  "name": "台北車站",
  "floors": [
    { "id": "tpe.f.1f", "label": "1F", "name": "1F 大廳", "ordinal": 0 },
    { "id": "tpe.f.b1", "label": "B1", "name": "B1 轉乘層", "ordinal": -1 },
    { "id": "tpe.f.b2", "label": "B2", "name": "台鐵、高鐵月台層", "ordinal": -2 },
    { "id": "tpe.f.b3", "label": "B3", "name": "板南線月台", "ordinal": -3 },
    { "id": "tpe.f.b4", "label": "B4", "name": "淡水信義線月台", "ordinal": -4 }
  ],
  "coverage": "主站體 1F、B1、台鐵與高鐵月台層、捷運 M 出口、板南線與淡水信義線月台",
  "not_covered": ["台北地下街", "京站", "台北轉運站", "2F 美食街"],
  "data_version": "2027-01-20.1",
  "data_status": "internal_prototype_unverified",
  "map_url": "https://<web 網域>/?lang=zh-TW"
}
```

樓層編號以描圖後的官方圖為準；上面的 B2、B3、B4 對應研究文件的樓層概念，尚未核對。

### 2. `search_poi`：找地點

用名稱、別名或類別找地點。這也是 AI 把「我在 M3」轉成 id 的主要方式。

| 參數 | 型別 | 說明 |
| --- | --- | --- |
| `query` | 字串，可空 | 名稱或別名，任何語言都比對，例如「M3」「高鐵售票」「Exit M3」「トイレ」 |
| `category` | 字串，可空 | 上面九種之一 |
| `floor_id` | 字串，可空 | 限定樓層 |
| `operator` | 字串，可空 | tra、thsr、metro |
| `accessible_only` | 布林，預設 false | 只要無障礙設施 |
| `limit` | 整數，預設 10，最多 30 |  |
| `locale` | 字串 | 見語系一節 |

回傳 `total`、`results`（Place 陣列，依相符程度排序，每筆加 `match` 說明比對到名稱或哪個別名）。超過上限時加 `narrow_by`，列出可用來縮小範圍的樓層或類別與筆數。

範例：`search_poi(query="高鐵 售票")` → 回傳高鐵售票處與自動售票機，各附 `view_url`。

### 3. `get_poi`：單一地點詳情

輸入：`poi_id`、`locale`。回傳 Place 加上：`description`、`aliases`（各語言）、`hours`（MVP 沒有營業時間資料時回 `null`）、`facilities`（例如有無哺乳室）、`nearby`（同區最近 5 個地點與步行公尺數）、`connectors`（最近的電梯或電扶梯）。

AI 規則寫在 tool 說明裡：`hours` 為 `null` 時，要說「沒有營業時間資料」，不能自己推測。

### 4. `find_nearby`：某處附近有什麼

依路網實際步行距離排序，不是直線距離。

| 參數 | 型別 | 說明 |
| --- | --- | --- |
| `near` | 字串，必填 | 起點，地點 id 或文字（見下一節） |
| `category` | 字串，可空 | 例如 food、toilet |
| `query` | 字串，可空 | 例如「便當」「咖啡」 |
| `max_walk_min` | 整數，預設 10 | 單程步行上限 |
| `accessible` | 布林，預設 false | 用無障礙路線計算 |
| `then_to` | 字串，可空 | 之後要去的地方；有填時每筆多回傳從該地點走去 `then_to` 的時間 |
| `limit` | 整數，預設 5，最多 15 |  |
| `locale` | 字串 |  |

```json
{
  "near": { "id": "tpe.poi.exit-m3", "name": "捷運 M3 出口", "resolved_from": "M3" },
  "then_to": { "id": "tpe.poi.thsr-gate", "name": "高鐵驗票閘門", "resolved_from": "高鐵月台" },
  "results": [
    {
      "place": { "id": "tpe.poi.food-b1-03", "name": "（示意）B1 便當店", "category": "food", "floor": { "label": "B1" }, "hours": null },
      "walk_from_near_min": 4,
      "walk_to_then_min": 3,
      "total_walk_min": 7,
      "route_url": "https://<web 網域>/r?from=tpe.poi.exit-m3&to=tpe.poi.food-b1-03"
    }
  ],
  "notes": ["營業時間沒有資料", "步行時間為示意值，未經現場實測"]
}
```

`then_to` 是為了主情境「40 分鐘後搭高鐵」：AI 直接拿 `total_walk_min` 比較剩餘時間，不用自己做加減。

### 5. `plan_route`：跨樓層路線

唯一能給路線的 tool。後端用 A\* 或 Dijkstra 在 Edge 與 Connector 合成的圖上算。

| 參數 | 型別 | 說明 |
| --- | --- | --- |
| `from` | 字串，必填 | 起點，id 或文字 |
| `to` | 字串，必填 | 終點，id 或文字 |
| `accessible` | 布林，預設 false | true 時只走無障礙路段與電梯 |
| `avoid` | 陣列，可空 | `stairs`、`escalator` |
| `locale` | 字串 |  |

```json
{
  "from": { "id": "tpe.poi.exit-m3", "name": "捷運 M3 出口" },
  "to": { "id": "tpe.poi.thsr-platform", "name": "高鐵月台" },
  "accessible": false,
  "distance_m": 210,
  "duration_s": 240,
  "floor_changes": 2,
  "gates": [{ "id": "tpe.poi.thsr-gate", "name": "高鐵驗票閘門", "note": "需持票通過" }],
  "steps": [
    { "floor": "1F", "instruction": "從 M3 出口進站，往大廳南側", "distance_m": 60, "landmark": "大廳服務台" },
    { "floor": "1F→B1", "instruction": "搭電扶梯下到 B1", "connector": "tpe.c.esc-05" },
    { "floor": "B1", "instruction": "直走到高鐵驗票閘門", "distance_m": 90 },
    { "floor": "B1→B2", "instruction": "過閘門後搭電扶梯到月台", "connector": "tpe.c.esc-12" }
  ],
  "map_url": "https://<web 網域>/r?from=tpe.poi.exit-m3&to=tpe.poi.thsr-platform&lang=zh-TW",
  "data_version": "2027-01-20.1",
  "notes": ["示意資料，未經現場驗證"]
}
```

上面的距離、步驟與編號都是示意，不是真實路線。時間計算（假設）：步行 1.2 公尺／秒、無障礙 0.8 公尺／秒、每段電扶梯加 30 秒、每次電梯加 90 秒等候，數值於現場實測後校正。

## 沒有定位時怎麼給起點

使用者自己說在哪裡，AI 把那句話原樣放進 `from`、`near` 或 `to`，由後端解析成地點 id；AI 不自己猜 id。

**可以接受的寫法：**

- 地點 id：`tpe.poi.exit-m3`（AI 前一輪拿到的）。
- 出口代號：`M3`、`m3`、`M3出口`、`Exit M3`、`M3 出口`。
- 名稱或別名，中、英、日都比對：`高鐵月台`、`THSR platform`、`新幹線ホーム`（日文別名 MVP 只為主要地點建）。
- 地標：`大廳服務台`、`東三門`、`北一門`、`微風廣場入口`（地標是 POI 或 Landmark，需在描圖時建別名）。
- 群組：`高鐵月台`、`台鐵月台`、`廁所` 這類對到多個地點的詞。

**解析規則（Laravel 端）：**

1. 完全符合 id → 直接用。
2. 正規化後查別名表：去空白、全形轉半形、大小寫不分、去掉「出口」「門」「站」等字尾再比一次。
3. 對到一個 → 用它，並在回傳的 `resolved_from` 寫原字串，讓 AI 可以向使用者複述「從 M3 出口出發」。
4. 對到群組（例如高鐵月台）→ 終點取路網最近的成員，回傳加 `alternatives`；起點則回 `AMBIGUOUS_PLACE` 要 AI 問。
5. 對到多個不相關地點 → 回 `AMBIGUOUS_PLACE` 和最多 5 個候選。
6. 都對不到 → 回 `PLACE_NOT_FOUND` 和最多 3 個拼寫相近的建議。
7. 認得但不在範圍（地下街 Y12、京站、轉運站）→ 回 `OUT_OF_COVERAGE`，說明 MVP 沒做這區。

**別名表：** 一張 `aliases` 資料表（地點 id、語言、別名、來源），描圖時順手填中英兩種；日文先做出口、月台、售票、廁所、服務台。上線後記錄對不到的查詢字串（不存使用者資料），每週補別名。這跟 RAG 專有名詞別名字典是同一招，可共用整理流程。

**付費區：** 起點在閘門內時（例如「我在板南線月台」），路線會帶出閘門；`gates` 列出途中要過的閘門，AI 要提醒需持票或刷卡。

## 語系

`locale` 收 `zh-TW`、`en`、`ja`，預設 `zh-TW`；也接受 Seeulair 訪客 MCP 用的 `zh-cht`，視同 `zh-TW`。

- **搜尋不分語系：** `query` 在所有語言的名稱與別名裡比對，`locale` 只決定回傳文字用哪種語言。
- **退回順序：** 要求的語言沒有時，依序退回 `en`、`zh-TW`，並在 `name_locale` 標出實際語言。這和 Seeulair 訪客 MCP 的「退回繁中、再英文」順序相反，因為台北車站的外國旅客較多，英文是較安全的退回（假設）。
- **資料現況：** MVP 規劃文件的 POI 只有中、英名稱。日文先補約 30 個主要地點（假設）：出口、月台、售票、廁所、服務台、電梯。
- **路線文字：** `steps[].instruction` 由後端用模板產生（「搭電扶梯下到 B1」），三種語言各一套模板，不交給 AI 翻譯，避免方位或樓層被改寫。
- **地圖網址：** `map_url` 與 `view_url` 帶 `lang=`，網頁用同一語言開。

## 網頁地圖分享連結

連結一律由後端產生並放在回傳裡，AI 只轉貼，不自己組網址。

| 欄位 | 出現在 | 打開後 |
| --- | --- | --- |
| `view_url` | 每個 Place | 地圖切到該地點的樓層並標出位置 |
| `route_url` | `find_nearby` 每筆結果 | 從 `near` 到該地點的路線 |
| `map_url` | `plan_route`、`get_venue` | 整條跨樓層路線，可逐步切樓層 |

**網址格式（草案）：** `/p/<地點 id>`、`/r?from=<id>&to=<id>&acc=1&lang=en`。用查詢字串而不是示意網頁現在的 `#r-...`，讓聊天軟體能抓到預覽卡；網頁同時接受舊格式。

**只放 id，不放座標或文字：** 網址穩定、可重現，改圖後同一條連結會用新資料重算；回傳的 `data_version` 讓我們查舊對話時知道當時用哪一版。

**原型期間：** 網頁也只限內部，打開連結需要同一組存取方式（見下一節）。外部的人點到會看到「內部測試中」。網域還沒定。

## 連線、存取、用量限制

MCP 走 Streamable HTTP、全唯讀、不保留連線狀態；原型只給拿到金鑰的內部成員用。

| 項目 | 規格 | 備註 |
| --- | --- | --- |
| 傳輸 | Streamable HTTP，單一 endpoint，例如 `/mcp`；不開 session，回 JSON 不用 SSE | 每次呼叫獨立，方便水平擴充與快取 |
| 回傳格式 | 每個 tool 有 `outputSchema`，回 `structuredContent`，`content` 另附一段給人看的摘要 | 只看文字的用戶端也能用 |
| 唯讀標示 | 每個 tool 標 `readOnlyHint: true`、`destructiveHint: false`、`idempotentHint: true`、`openWorldHint: false` | 沒有任何寫入 tool；改資料只走 QGIS → 匯入流程 |
| 存取（原型） | 每人一把金鑰，放在連線網址或 `Authorization` 標頭；可隨時停用單一金鑰 | Claude、ChatGPT 自訂連線能不能帶固定標頭待實測；不能的話用網址帶金鑰 |
| 存取（之後） | 換成 OAuth，和網頁登入共用 | 公開上線、授權拿到之後再做 |
| 用量限制 | 每把金鑰每分鐘 60 次；`plan_route` 與帶 `then_to` 的 `find_nearby` 各算 3 次（假設） | 超過回 `RATE_LIMITED` 與 `retry_after_s` |
| 回應時間 | `plan_route` p95 300 毫秒內（假設） | Redis 快取，鍵為起點、終點、無障礙、資料版本 |
| 紀錄 | 記 tool 名稱、參數字串、耗時、結果碼與金鑰代號；不記使用者對話內容 | 用來補別名、找錯路 |

**不做的事：** 即時定位、寫入、訂票或時刻表、營業時間與即時設施狀態（電梯維修等）。時刻與月台號這類問題，tool 說明要求 AI 引導使用者看官方資訊。

## 錯誤處理

錯誤用 MCP 的 tool 錯誤結果（`isError: true`）回傳，內容固定為 `code`、`message`、`hint`，可附候選；目的是讓 AI 自己改參數重試或反問使用者。

| code | 什麼時候 | 附帶 | AI 該怎麼做 |
| --- | --- | --- | --- |
| `PLACE_NOT_FOUND` | 對不到任何地點 | 最多 3 個相近建議 | 用建議重試，或請使用者描述附近看到的標示 |
| `AMBIGUOUS_PLACE` | 一個字串對到多個地點 | 最多 5 個候選（Place） | 反問使用者是哪個 |
| `OUT_OF_COVERAGE` | 認得但 MVP 沒做的區域（地下街、京站、轉運站、美食街） | 區域名稱 | 說明這區還沒有資料，不自己指路 |
| `NO_ROUTE` | 兩點之間沒有路，或無障礙條件下走不到 | 哪個條件擋住 | 說明原因，必要時問是否可改走一般路線 |
| `INVALID_ARGUMENT` | 類別、樓層等參數不合法 | 合法值清單 | 修正參數重試 |
| `VENUE_NOT_FOUND` | `venue_id` 不存在 | 可用場域 | 改用預設場域 |
| `RATE_LIMITED` | 超過用量 | `retry_after_s` | 稍後再試，不重複發送 |
| `UNAUTHORIZED` | 金鑰缺少或已停用 | 無 | 告訴使用者連線未授權 |
| `INTERNAL` | 後端失敗 | 追蹤編號 | 說暫時查不到，不猜答案 |

**不是錯誤的情況：** 要求的語言沒有時退回其他語言並標 `name_locale`；群組終點取最近成員並附 `alternatives`；搜尋結果一筆都沒有時回 `total: 0`。

**每個 tool 說明都寫明的規則：** 路線只能來自 `plan_route` 或 `find_nearby`；查不到就說查不到；回答附 `map_url`；資料是內部原型，未經現場驗證。

## 測試情境

下面 10 題是 MVP 規劃文件「20 題情境測試」的前半，每題在 Claude 與 ChatGPT 各跑一次；通過條件是路線全部來自 tool、數字與網頁一致。

| # | 使用者說 | 預期呼叫 | 通過條件 |
| --- | --- | --- | --- |
| 1 | 我在 M3 出口，40 分鐘後搭高鐵，附近吃什麼、怎麼去月台 | `find_nearby(near="M3", category="food", then_to="高鐵月台")` → `plan_route` | 只推薦 `total_walk_min` 留得下用餐時間的餐廳；說明沒有營業時間資料；附 `map_url`；提醒過高鐵閘門要票 |
| 2 | 從板南線月台到台鐵售票處怎麼走 | `plan_route` | 步驟包含出捷運閘門；`gates` 不為空 |
| 3 | 我推婴兒車，從 M3 到高鐵月台 | `plan_route(accessible=true)` | 只走電梯；時間比一般路線長 |
| 4 | Where is the nearest toilet from Exit M3? | `find_nearby(near="Exit M3", category="toilet")` | 英文回答；`view_url` 帶 `lang=en` |
| 5 | M3出口から台湾高鉄の改札まで | `plan_route(locale="ja")` | 日文步驟；缺日文名的地點標 `name_locale` |
| 6 | 我在廁所旁邊，要去淡水信義線 | `plan_route` 回 `AMBIGUOUS_PLACE` | AI 反問哪個廁所，不自己選 |
| 7 | 怎麼去 Y12 出口 | `plan_route` 回 `OUT_OF_COVERAGE` | AI 說地下街還沒資料，不編路線 |
| 8 | 我坐輪椅，從淡水信義線月台到台鐵月台 | `plan_route(accessible=true)` | 有路則全程電梯；沒路則回 `NO_ROUTE` 並說明是哪段缺 |
| 9 | 高鐵售票處在哪 | `search_poi` | 回傳樓層與 `view_url`，不給路線 |
| 10 | 10:15 那班高鐵在哪個月台 | 不呼叫或只呼叫 `search_poi` | AI 說沒有時刻資料，建議看高鐵官方資訊，不猜月台 |

後 10 題建議來自內部同事實際問法（12/28 開始描圖後收集）。另加一組自動測試：用同一組起終點比對 MCP 與網頁 API 的距離、時間是否完全相同。

## 假設與待確認

MCP 層本身不大，工作量主要在後端的路徑服務與別名解析；下面的估計都算在 MVP 規劃文件 M3（1/18–3/12）裡。

**工作量（假設，一位後端）：**

- 別名表與地點解析：約 1 週。
- 5 個 tool 的 MCP 層、金鑰、用量限制：約 1–1.5 週。
- `then_to` 與群組終點：約 0.5 週。
- 20 題情境測試與修正：約 1 週。

**待確認：**

1. **MCP 放哪裡（已定）：** Hathaway 12/13 選另開獨立 endpoint。
2. **後端人選：** 仍未定，決定 M3 何時開始。
3. **MCP 實作語言：** Python FastMCP 或 Laravel 套件，由後端人選依熟悉度決定。
4. **Claude、ChatGPT 自訂連線的存取方式：** 能否帶固定金鑰標頭，建議 M3 一開始先用一個空的測試 endpoint 實測。
5. **網頁網域：** 決定 `map_url` 與 `view_url` 的網址。
6. **樓層編號：** B2、B3、B4 的對應以描圖時的官方圖為準。
7. **步行速度與等候時間：** 1.2、0.8 公尺／秒、電扶梯 30 秒、電梯 90 秒都是假設，要現場實測。
8. **餐廳資料：** MVP 範圍不含地下街與 2F 美食街，1F、B1 的 food POI 可能很少；主情境的推薦會很薄，demo 前要決定是否加描 2F。

**來源：** Hathaway 的 Google 文件「台北車站 Spatial Web + MCP｜產品與技術研究」第 6、7、8、10 節；Claude 文件「台北車站 Spatial Web + MCP｜MVP 規劃」（rev 34）；Seeulair 訪客 MCP 的 tool 說明（2026-12-13 讀取）。
