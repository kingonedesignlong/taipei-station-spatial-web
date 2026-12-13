<!-- 匯出自 Google 文件「台北車站 Spatial Web + MCP｜產品與技術研究」（2026-12-13）。內容照原文，只轉成 Markdown 格式。 -->

# 台北車站 Spatial Web + MCP

產品與技術研究｜2026-12-13｜規劃草案

## 1. 產品定位

建立 Web-first、MCP-enabled 空間資訊與導航服務。網頁供人類使用，MCP 供 AI Agent 呼叫，共用 Spatial Data。以台北車站為首個示範場域，未來延伸至商場、機場、醫院、展覽館。明確排除 Kiosk、原生 App、Beacon、AR 與即時室內定位。

## 2. 地圖與空間分析

原圖為 2014.11 立體導覽圖。主要區域包括台鐵、高鐵、捷運板南線及淡水信義線、Y 台北地下街、K 車站地下街、Z 站前地下街、R 中山地下街、京站與轉運站。主要樓層概念：1F 大廳、B1 轉乘與地下街、B2 台鐵高鐵月台、B3 板南線、B4 淡水信義線；實際樓層及連接須以官方圖資核對。動線分為水平、垂直、跨運具、商業及跨區域。原圖缺少比例尺與精確距離，不能直接作正式導航。

## 3. 圖資來源

- 臺北捷運：前文記載 2026.05 版，適合通道拓撲。https://web.metro.taipei/img/ALL/INFOPDF/051.pdf
- 台灣高鐵：前文記載 2025.01 版，適合立體樓層參考。https://www.thsrc.com.tw/event/map/Taipei2.pdf
- 台鐵車站資訊：https://www.railway.gov.tw/tra-tip-web/tip/tip00H/tipH41/viewStaInfo/1000
- 四區互動地圖（非官方）：https://ju0520.github.io/Taipei_Station/
- 京站：https://www.qsquare.com.tw/floor.php
- 台北地下街政府標租配置圖：前文提及 2026 年文件，但未保留可核實的直接網址，待補。

以上版次及連結本次未重新驗證。

## 4. 競品與案例

- Mappedin：https://www.mappedin.com/ — 網頁地圖、AI 建圖、CMS、SDK、路徑與 QR 接續。
- Pointr：https://www.pointr.tech/ — 室內定位、AI 建圖、MCP Beta 方向。https://www.pointr.tech/demo-day/v9.4
- MapsPeople：https://www.mapspeople.com/ — 企業空間 SaaS、路徑及 API。
- OpenStreetMap：https://www.openstreetmap.org/ — 開放地圖資料，可整合路徑與第三方 MCP。
- 亞旭台北車站通／台灣車站行：https://twsmartcity.org.tw/smart_application/29 — 歷史案例，前文記載約 4,500 Beacon、6 萬下載、50 萬導航、250 商家，屬歷史成果，未重新核實。
- JR 東日本 Sta.Navi：https://apps.apple.com/tw/app/sta-navi/id1495933332 — 複合車站地圖與設施搜尋。

其他參考：臺北捷運 2025 無障礙導航 PoC、PRSONAS × Mappedin AI 服務台。前文案例數字及功能未重新驗證，不能視為目前商轉狀態。優先研究 Mappedin 網頁體驗、Pointr MCP 與亞旭既有營運經驗。

## 5. Web 功能與系統架構

Web/PWA → REST API → Spatial Service Layer ← MCP Server ← ChatGPT / AI Agent。

共用 Laravel Service Layer：POI Service、Map Service、Routing Engine、Venue Service。資料層採 MySQL Spatial、Redis、GeoJSON。網頁支援多樓層切換、縮放、POI 點擊、搜尋、起終點選擇、跨樓層路線及分享網址。使用者自行確認起點，不提供即時位置追蹤。

## 6. 空間資料模型

Venue（場域）、Floor（樓層）、Zone（區域）、POI（興趣點）、Entrance（出入口）、Node（交叉口與轉角）、Edge（通道）、Connector（電梯、樓梯、電扶梯）、Landmark（地標）。視覺地圖與路徑拓撲分離；節點需有樓層、座標，邊需有距離、方向、無障礙及通行狀態。LLM 理解意圖，A* 或 Dijkstra 計算路徑，避免由 LLM 猜測動線。

## 7. MCP Tools

- `get_venue`：場域資訊
- `list_floors`：樓層清單
- `get_floor_map`：樓層地圖
- `search_poi`：搜尋商家與設施
- `get_poi`：地點詳細資訊
- `find_nearby`：指定地點周邊設施
- `plan_route`：跨樓層路徑
- `estimate_walk_time`：步行時間
- `get_entrances`：出入口
- `get_accessible_route`：無障礙路徑
- `generate_map_link`：分享導航網址

### 模擬回傳（非真實路徑）

```json
{
  "origin": "M3",
  "destination": "Y12",
  "distance_m": 420,
  "duration_seconds": 360,
  "floor_changes": 1,
  "accessible": true,
  "steps": [
    {
      "floor": "B1",
      "instruction": "沿地下通道前往轉乘節點"
    }
  ],
  "map_url": "https://example.com/route/M3/Y12"
}
```

## 8. 技術選型

前端 Vue 3 / React；2D MapLibre GL JS；3D Three.js；資料格式 GeoJSON / IMDF；後端 Laravel；MySQL Spatial；Redis；A* / Dijkstra；MCP Streamable HTTP；AWS 部署。第一階段不必導入圖形資料庫。

## 9. MVP 與 PoC

納入：多樓層互動網頁、POI 管理與搜尋、跨樓層及無障礙路徑、分享網址、MCP Server、RWD。排除：即時定位、Beacon、原生 App、Kiosk、AR。

Phase 1：整合圖資與數位化空間拓撲。Phase 2：網頁地圖與使用者手動確認起點。Phase 3：MCP 查詢與路徑規劃。Phase 4（選配）：商家推薦、優惠及交易整合。

## 10. 使用情境與風險

使用者詢問：我在台北車站 M3 出口，還有 40 分鐘才搭高鐵，附近有什麼餐廳？吃完怎麼去高鐵月台？AI 透過 MCP 取得 POI、路徑、距離及步行時間，提供推薦及網頁地圖連結。時間、營業狀態與月台資訊須有可靠資料來源。

主要風險：官方圖資授權、空間資料數位化、路徑拓撲正確性、資料更新、無障礙設施狀態。正式上線前需現場驗證。本文為前述對話的整理版，未重新查證外部來源或實測 SDK；原始圖與聊天中的示意圖未嵌入。
