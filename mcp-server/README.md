# 台北車站空間導航 MCP Server（內部原型）

照「台北車站 Spatial Web｜MCP 規格（MVP）」做的獨立 MCP 服務：5 個唯讀 tool，讓 AI 查地點、找周邊、算跨樓層路線。路線一律由這裡的路徑演算法算，不讓 AI 猜。

> **全部是示意資料。** `data/sample/` 裡的樓層、位置、距離都是依 `mockup/index.html` 的示意圖換算，不是台鐵、高鐵、台北捷運的官方平面圖，也沒有描官方圖的幾何。步行速度、電扶梯與電梯時間是規格標為「假設」的數字，還沒現場實測。只供內部測試，不要部署到公開網址。

## 快速開始

需要 Python 3.10 以上。

```bash
cd mcp-server
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"

pytest                      # 跑全部測試
tpe-spatial-mcp --dev       # 本機開發：http://127.0.0.1:8765/mcp ，不用金鑰
```

正式（內部測試）啟動一定要設金鑰，沒設會拒絕啟動：

```bash
export TPE_MCP_KEYS="hathaway:換成一串長隨機字串,tester2:另一串"
tpe-spatial-mcp --host 0.0.0.0 --port 8765
```

呼叫時帶 `Authorization: Bearer <金鑰>`，或在連線網址加 `?key=<金鑰>`（Claude、ChatGPT 自訂連線能不能帶固定標頭還要實測，所以兩種都收）。`/healthz` 不需要金鑰，回傳資料版本。

用 curl 試一次：

```bash
curl -s http://127.0.0.1:8765/mcp/ \
  -H "accept: application/json, text/event-stream" -H "content-type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"plan_route","arguments":{"from":"M3","to":"高鐵月台"}}}'
```

## 為什麼用 Python

規格把實作語言留給後端人選決定（Python FastMCP 或 Laravel 套件）。原型先用 Python：

- 官方 `mcp` SDK 直接支援 Streamable HTTP 的無狀態、回 JSON 模式，正是規格要的連線方式。
- Seeulair 訪客 MCP 的參數格式看起來是 Python FastMCP 產生的（推測），寫法可以對齊。
- SDK 固定在 1.x（`mcp>=1.12,<2`）。2.x 把 FastMCP 改名、API 也有變動，之後再評估升級。這裡用 SDK 的低階 `Server`，因為要讓錯誤結果同時帶 `isError` 與結構化內容，tool 又要公布 `outputSchema`。

路徑計算與地點解析都放在 `service.py`，MCP 層（`server.py`）只負責轉呼叫與包結果。規格的長期架構是「MCP 薄薄一層，呼叫 Laravel 空間 API，網頁地圖用同一組 API」；等 Laravel API 做好，只要換掉 `SpatialService`，tool 介面不用改。如果後端人選決定整個用 Laravel 寫，這份程式碼可以當規格的可執行版本與測試基準。

## 5 個 tool

| tool | 用途 | 重點 |
| --- | --- | --- |
| `get_venue` | 場域與樓層 | 樓層清單、涵蓋範圍、`not_covered`（地下街、京站、轉運站、2F 美食街）、資料版本 |
| `search_poi` | 找地點 | 名稱、別名、類別，中英日都比對；超過上限附 `narrow_by` |
| `get_poi` | 地點詳情 | 說明、各語言別名、`hours`（沒資料為 null）、附近 5 個地點、最近的電梯與電扶梯 |
| `find_nearby` | 附近有什麼 | 依路網步行時間排序；`then_to` 一次算「走去餐廳＋走去高鐵」的 `total_walk_min` |
| `plan_route` | 跨樓層路線 | 步驟、距離、時間、要過的閘門（進站或出站）、`accessible`（只走電梯）、`avoid`、`map_url` |

全部標 `readOnlyHint: true`、`destructiveHint: false`、`idempotentHint: true`、`openWorldHint: false`，每個都有 `outputSchema`，回傳 `structuredContent` 加一段給人看的摘要。

**起點怎麼給：** 沒有即時定位，AI 把使用者的原話放進 `from`、`near`、`to`，例如「M3」「M3 出口」「Exit M3」「台湾高鉄の改札」「我在廁所旁邊」。後端正規化（全形轉半形、大小寫、去空白、去掉「出口」「門」「Exit」等字首字尾）後查別名表：

- 對到一個地點 → 用它，回傳 `resolved_from` 讓 AI 複述。
- 對到群組（例如「廁所」「高鐵售票處」）→ 當終點取路網最近的成員並附 `alternatives`；當起點回 `AMBIGUOUS_PLACE` 讓 AI 反問。
- 認得但 MVP 沒做（Y／Z／K 開頭的地下街出口、京站、轉運站、美食街）→ `OUT_OF_COVERAGE`。
- 都對不到 → `PLACE_NOT_FOUND` 加最多 3 個拼寫相近的建議。

**錯誤：** 用 MCP 的 `isError: true` 回傳，內容固定 `code`、`message`、`hint`，可附候選。錯誤碼：`PLACE_NOT_FOUND`、`AMBIGUOUS_PLACE`、`OUT_OF_COVERAGE`、`NO_ROUTE`（附 `blocked_by`：accessible、avoid 或 network）、`INVALID_ARGUMENT`（附合法值）、`VENUE_NOT_FOUND`、`RATE_LIMITED`（附 `retry_after_s`）、`INTERNAL`（附追蹤編號）。金鑰錯誤在 HTTP 層直接回 401，內容是 `UNAUTHORIZED`。

**語系：** `zh-TW`（預設）、`en`、`ja`，也接受 `zh-cht`。名稱沒有要求的語言時依序退回 `en`、`zh-TW`，`name_locale` 標出實際語言。路線文字由模板產生，不交給 AI 翻譯。

## 時間與用量假設

都在 `src/tpe_spatial_mcp/config.py`，現場實測後改這裡。

| 項目 | 目前值 | 來源 |
| --- | --- | --- |
| 一般步行 | 1.2 公尺／秒 | 規格假設 |
| 無障礙步行 | 0.8 公尺／秒 | 規格假設 |
| 電扶梯 | 每層 30 秒 | 規格假設 |
| 電梯 | 等候 90 秒＋每層 10 秒 | 等候為規格假設，每層 10 秒是這裡補的假設 |
| 樓梯 | 每層 12 公尺，平地速度的 0.6 倍 | 這裡補的假設 |
| 用量 | 每把金鑰每分鐘 60 單位；`plan_route` 與帶 `then_to` 的 `find_nearby` 算 3 | 規格假設 |

分鐘數一律無條件進位。`find_nearby` 的 `walk_from_near_min`、`walk_to_then_min`、`total_walk_min` 各自進位，所以兩段相加可能比總數多 1 分鐘。

## 資料格式

`data/sample/taipei-main-station/` 是 MVP 規劃文件「GeoJSON 資料結構（草案）」的六類圖層，座標 WGS84：

| 檔案 | 內容 |
| --- | --- |
| `venue.json` | 場域名稱、資料版本、資料狀態（`sample_schematic`）、涵蓋範圍 |
| `floors.geojson` | 1F、B1、B2（台鐵與高鐵月台層）、B3（板南線）、B4（淡水信義線）。樓層編號是示意，以描圖時的官方圖為準 |
| `zones.geojson` | 大廳、通道、三家付費區 |
| `pois.geojson` | 23 個地點，類別為 exit、toilet、accessible_toilet、ticket、info、aed、gate、platform、food |
| `nodes.geojson` | 路網節點（junction、door、gate、connector_stop），標出是否在付費區內 |
| `edges.geojson` | 同層步行路段，`length_m` 由座標算出 |
| `connectors.geojson` | 電梯、電扶梯、樓梯，記停靠的節點與方向（both、up、down） |
| `aliases.json` | 別名表（地點、語言、別名、來源）、群組、MVP 沒做的區域 |

伺服器啟動時會檢查資料：id 參照、類別合法、路段兩端同層、`length_m` 和座標相差不超過 5%。有錯就拒絕啟動，不讓錯的路網上線。

示意資料由 `scripts/build_sample_data.py` 產生，要改就改腳本再重跑：

```bash
python scripts/build_sample_data.py
```

描圖後的正式資料照同樣格式放到另一個資料夾，用 `TPE_MCP_DATA_DIR` 指過去即可。M 出口在示意圖是獨立一頁，這裡放在 1F 往南平移；三樣示意餐飲（便當店、咖啡店、麵包店）是為了跑主情境補的，名稱都標「（示意）」。

## 環境變數

| 變數 | 預設 | 說明 |
| --- | --- | --- |
| `TPE_MCP_KEYS` | 空 | `代號:金鑰`，逗號分隔。紀錄只寫代號 |
| `TPE_MCP_ALLOW_NO_AUTH` | 空 | 設 `1` 等同 `--dev` |
| `TPE_MCP_DATA_DIR` | `data/sample` | 場域資料根目錄，底下每個子資料夾一個場域 |
| `TPE_WEB_BASE_URL` | `https://tpe-map.invalid` | 網頁地圖網域還沒定，先用保留網域；`view_url` 是 `/p/<id>?lang=`，路線是 `/r?from=&to=&acc=1&lang=` |
| `TPE_MCP_RATE_PER_MIN` | 60 | 每把金鑰每分鐘額度 |
| `TPE_MCP_HOST`、`TPE_MCP_PORT` | 127.0.0.1、8765 | 監聽位址 |

每次呼叫寫一行紀錄（logger `tpe_spatial_mcp.calls`）：tool 名稱、參數、耗時、結果碼、金鑰代號，不記使用者對話。

## 測試

```bash
pytest -q
```

`tests/test_scenarios.py` 透過真正的 MCP 用戶端呼叫（用戶端會用 `outputSchema` 檢查回傳），涵蓋規格「測試情境」的 10 題：

| # | 情境 | 測什麼 |
| --- | --- | --- |
| 1 | M3 出口，40 分鐘後搭高鐵，附近吃什麼 | `find_nearby` 加 `then_to`，依總時間排序、`hours` 為 null 有說明；`plan_route` 過高鐵閘門；兩個 tool 的時間一致 |
| 2 | 板南線月台到台鐵售票處 | 路線出捷運閘門，`gates` 不為空 |
| 3 | 推嬰兒車，M3 到高鐵月台 | 只走電梯，比一般路線久 |
| 4 | Where is the nearest toilet from Exit M3? | 英文名稱，`view_url` 帶 `lang=en` |
| 5 | M3出口から台湾高鉄の改札まで | 日文步驟；沒有日文名的地點退回英文並標 `name_locale` |
| 6 | 我在廁所旁邊，要去淡水信義線 | `AMBIGUOUS_PLACE`，3 個候選 |
| 7 | 怎麼去 Y12 出口 | `OUT_OF_COVERAGE` |
| 8 | 坐輪椅，淡水信義線月台到台鐵月台 | 全程電梯；拿掉一座電梯後回 `NO_ROUTE`、`blocked_by: accessible` |
| 9 | 高鐵售票處在哪 | `search_poi` 回兩處，附 `view_url` |
| 10 | 10:15 那班高鐵在哪個月台 | 伺服器端只能測 tool 說明與 `get_venue` 都寫明沒有時刻表；AI 會不會照做要在 Claude、ChatGPT 實測 |

其他測試：路徑引擎（最短時間、無障礙、避開設施、單向路段與單向電扶梯）、別名解析、資料檢查、HTTP 金鑰、用量限制。

## 還沒做的事

- **正式資料：** 12/28 開始描圖，描完照上面格式匯出；別名表要補日文與地標。
- **Laravel 空間 API 與 MySQL Spatial：** 目前在本機記憶體算。API 做好後換掉 `SpatialService`，並加「同一組起終點，MCP 與網頁 API 的距離、時間完全相同」的自動測試。
- **網頁地圖接新網址：** 示意網頁現在用 `#r-...`，要改成接 `/p/<id>` 與 `/r?from=&to=` 格式；網域待定。
- **快取與多台主機：** 路線快取和用量限制目前在單一程序記憶體，多台主機時改 Redis。
- **存取：** 目前是固定金鑰；公開上線、授權拿到後改 OAuth。Claude、ChatGPT 自訂連線帶金鑰的方式要實測。
- **2F 美食街：** 主情境的餐飲推薦目前只有三家示意店，是否加描 2F 待決定。
- **時間校正：** 步行速度、電扶梯、電梯時間要現場實測。
