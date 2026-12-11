# LearnForge 路線圖

> 本 repo 後續工作的單一真相源。做完一項，就在同一個 commit 刪掉那一列；新工作只加在這裡。已完成的歷史在 [驗收清冊](docs/ACCEPTANCE.md)、[REVIEW](REVIEW.md) 與 git log，不在路線圖。
> 現況段是 2026-12-11 的快照（基準 `9a75f53` 與本次逐題複習功能），開工前先重查 GitHub。

## 現況

單機、local-first 的自適應自修原型（每位學習者、每個科目各自隔離教材、作答、掌握證據與複習日期）。2026-12-06 起 P0 單機原型驗收與 P1 安全補驗收都已**限定範圍**結案，結案範圍、證據與排除項目見 [驗收清冊](docs/ACCEPTANCE.md)，不再列為待辦：

- P0 交付 commit `24aeab0`（CI 47616976221、CodeQL 47616976109 均成功）；P1 代表性補驗收（程序隔離與 OCR、暫存復原、PDF／DOCX 不可信輸入、舊 origin 資料遷移）收在 `3ba2cee`。
- 最近一次 `main`（`2ea0d85`，只改 `REVIEW.md`）：CI 與 CodeQL 成功。怎麼查：`gh run list --repo SanHsien/learnforge --limit 5`。
- 已知限制仍成立：macOS 4 GiB 整組硬記憶體限制、通用後代逃逸、永久 OS 終止拒絕、實際斷電、Safari／Windows WebKit 原生媒體、長期 OCR 記憶體成長；寫在 [驗收清冊](docs/ACCEPTANCE.md)「排除項目及已知限制」與 [SECURITY](SECURITY.md)，**不等同通過**。
- 名稱：2026-12-06 查核已有同名教育軟體與近似商標線索，官方個案結果沒取得（USPTO TSDR 回 401／403／404，TIPO 無個案頁），詳見 [REVIEW](REVIEW.md)「LearnForge 名稱查核」。目前只是原型代稱。
- repo 於 2026-11-22 建立，晚於艦隊的一次性歷史壓縮，所以不壓縮；`multi-commit` 已用 `fleet-waiver` 豁免（理由寫在 `.github/dependabot.yml`）。

- P2 已新增逐題複習排程及待複習、錯題清單（目前以正規化題目文字識別）；功能測試已通過，瀏覽器互動仍待驗證。

## 近期：可以直接動手

| 項目 | 為什麼 | 驗收方式 | 建議執行者 | 證據 |
| --- | --- | --- | --- | --- |
| P2 知識點、題庫、評量及可解釋熟練度 | 逐題複習與錯題本已實作；需明確知識點及題目關聯 | 合成資料驗證跨科隔離、備份相容與學習證據 | 開發代理 | [README](README.md) |
| 專案維護 | 精簡 README、同步 REVIEW 與 CHANGELOG、統一安裝和 Windows 啟動入口、完整備份及工作流程成本檢視 | 文件與實際指令一致，合成資料還原測試 | 開發代理 | [AGENTS](AGENTS.md) |

## 中期：等條件成立再做

| 項目 | 觸發條件 | 驗收方式 | 建議執行者 | 證據 |
| --- | --- | --- | --- | --- |
| 商業發布前重新命名並完成正式商標查核 | 要商業發布、公開部署或對外募集使用者之前 | 新名稱完成 TIPO／USPTO／WIPO 個案檢索（相同與近似文字，第 9、41、42 類）並留下官方結果；README、SECURITY、架構、套件名同步；**IndexedDB、備份 schema、轉錄目錄識別碼要不要跟著換，須先寫舊資料遷移方案**（目前刻意保留舊識別碼） | 維護者 | [REVIEW](REVIEW.md)「LearnForge 名稱查核」 |
| P4 多帳號、授權、雲端同步與加密備份 | 伺服器端權限與資料生命週期設計完成 | 設計文件通過獨立審查；後端授權與隱私審核完成後才可公開部署或啟用 GitHub Pages；`learnerId`／`subjectId` 隔離升級為帳號級授權並有負向測試 | Claude Opus | [SECURITY](SECURITY.md) |
| P3 AI 自適應診斷、多模型、語意搜尋、家教與儀表板 | 建立匿名教材與人工評量規準 | 規準文件加合成資料評測；接入第三方 AI 的流程明示送出的資料與目的地，預設不自動傳送 | Claude Opus | [AGENTS](AGENTS.md)「不可違反的資料界線」 |
| 複習間隔（1／3／7／14 天）校準 | 有真實或合成的作答時間序列可供評估 | 實驗報告說明資料來源與方法；README 的「未校準」措辭才可改 | Claude Opus | [README](README.md)「功能邊界」 |
| 補驗 Safari／Windows WebKit 媒體與 macOS 4 GiB 硬限制 | 目標使用者實際用到 Safari 或 macOS 轉錄，或 macOS 出現可行的整組記憶體限制手段 | 對應實機（或 runner）測試留下 run id 與結果；通過才可從「已知限制」移除 | Claude Sonnet | [驗收清冊](docs/ACCEPTANCE.md) |

## 刻意不做

| 不做什麼 | 理由 | 什麼情況下重新考慮 |
| --- | --- | --- |
| 公開部署或啟用 GitHub Pages | `learnerId`／`subjectId` 與 IndexedDB 只是瀏覽器端邏輯隔離，沒有帳號級授權與加密 | 後端授權與隱私審核完成 |
| 把真實家人教材、作答或憑證提交 Git，或用它們測試 | 公開 repo；測試一律用合成資料 | 不會 |
| 宣稱 1／3／7／14 天複習間隔是最佳策略 | 未經實驗校準 | 見中期「複習間隔校準」 |
| 為已知限制（千輪 OCR 記憶體成長、完整 OS 程序覆蓋）繼續追查 | 2026-12-06 維護者調整 P0 範圍時明確排除 | 目標使用情境變更（例如多人共用主機） |

## 維護方式

做完一項，就在同一個 commit 刪那一列並更新「現況」的日期與 SHA；完成前跑 `npm ci`、`npm test` 與所有 `src/*.js`、`tests/*.js` 的 `node --check`（[AGENTS](AGENTS.md)）。艦隊側用 `python -m fleet_ops audit` 檢查本檔有沒有跟上工作。
