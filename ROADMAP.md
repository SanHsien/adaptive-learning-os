# LearnForge 路線圖

> 本 repo 後續工作的單一真相源。做完一項，就在同一個 commit 刪掉那一列；新工作只加在這裡。已完成的歷史在 [驗收清冊](docs/ACCEPTANCE.md)、[REVIEW](REVIEW.md) 與 git log，不在路線圖。
> 現況段是 2026-12-11 的快照（P2 基準 `b27e149`、文件基準 `3fb401f`、備份基準 `fb49732`），開工前先重查 GitHub。

## 現況

單機、local-first 的自適應自修原型（每位學習者、每個科目各自隔離教材、作答、掌握證據與複習日期）。2026-12-06 起 P0 單機原型驗收與 P1 安全補驗收都已**限定範圍**結案，結案範圍、證據與排除項目見 [驗收清冊](docs/ACCEPTANCE.md)，不再列為待辦：

- P0 交付 commit `24aeab0`（CI 47616976221、CodeQL 47616976109 均成功）；P1 代表性補驗收（程序隔離與 OCR、暫存復原、PDF／DOCX 不可信輸入、舊 origin 資料遷移）收在 `3ba2cee`。
- P2 `b27e149`：CI 48803470334 與 CodeQL 48803470348 成功。怎麼查：`gh run list --repo SanHsien/learnforge --limit 5`。
- 已知限制仍成立：macOS 4 GiB 整組硬記憶體限制、通用後代逃逸、永久 OS 終止拒絕、實際斷電、Safari／Windows WebKit 原生媒體、長期 OCR 記憶體成長；寫在 [驗收清冊](docs/ACCEPTANCE.md)「排除項目及已知限制」與 [SECURITY](SECURITY.md)，**不等同通過**。
- 名稱：2026-12-06 查核已有同名教育軟體與近似商標線索，官方個案結果沒取得（USPTO TSDR 回 401／403／404，TIPO 無個案頁），詳見 [REVIEW](REVIEW.md)「LearnForge 名稱查核」。目前只是原型代稱。
- repo 於 2026-11-22 建立，晚於艦隊的一次性歷史壓縮，所以不壓縮；`multi-commit` 已用 `fleet-waiver` 豁免（理由寫在 `.github/dependabot.yml`）。

- P2 已實作知識點、題庫、逐題複習、錯題本及可解釋掌握證據。Chrome 合成資料驗收涵蓋新增、答對、答錯及跨科隔離；完整備份 `fb49732` 已加入，CI 48806884218、CodeQL 48806884303 成功，Node 44/44 與 Chrome 合成資料匯出、還原、拒絕竄改測試通過。

## 近期：可以直接動手

| 項目 | 為什麼 | 驗收方式 | 建議執行者 | 證據 |
| --- | --- | --- | --- | --- |
| P3 AI 自適應診斷、多模型、語意搜尋、家教與儀表板 | 合成教材與人工評量規準已建立；本機診斷與下一題推薦已實作，已加入家教指令預覽、逐次同意與選用本機診斷分類摘要；本機語意搜尋 API 與介面已實作，中文合成樣本完整匹配 47/62（原基準 39/62），涵蓋跨領域與無相關結果；保留 E5 與 0.85 門檻並加入距最高分 0.015 的候選篩選，Chrome 隔離驗收通過，搜尋品質仍待改善；題庫最新作答儀表板已實作並通過 Chrome 隔離測試；選用多輪家教及三家供應商 API 已實作，Chrome 模擬回覆驗證逐次同意與歷史隔離；本機 Qwen3 0.6B 五案探索性推論暴露掌握誤判、科學解釋及多輪缺陷，正式產品提示詞重測 T2 仍未達預期，未採納為正式家教預設；真實供應商連線與人工教學品質評量仍待完成 | 依 [P3 評量規準](docs/P3-EVALUATION.md) 驗收；第三方 AI 傳輸須明示資料及目的地，預設不自動傳送 | 開發代理 | [AGENTS](AGENTS.md) |

## 中期：等條件成立再做

| 項目 | 觸發條件 | 驗收方式 | 建議執行者 | 證據 |
| --- | --- | --- | --- | --- |
| 商業發布前重新命名並完成正式商標查核 | 要商業發布、公開部署或對外募集使用者之前 | 新名稱完成 TIPO／USPTO／WIPO 個案檢索（相同與近似文字，第 9、41、42 類）並留下官方結果；README、SECURITY、架構、套件名同步；**IndexedDB、備份 schema、轉錄目錄識別碼要不要跟著換，須先寫舊資料遷移方案**（目前刻意保留舊識別碼） | 維護者 | [REVIEW](REVIEW.md)「LearnForge 名稱查核」 |
| P4 多帳號、授權、雲端同步與加密備份 | 本機加密備份已實作，Chrome 合成資料匯出／還原及錯誤密碼隔離驗收通過；[安全設計草案](docs/P4-SECURITY-DESIGN.md)待獨立審查 | 設計文件通過獨立審查；後端授權與隱私審核完成後才可公開部署或啟用 GitHub Pages；`learnerId`／`subjectId` 隔離升級為帳號級授權並有負向測試 | Claude Opus | [SECURITY](SECURITY.md) |
| 複習間隔實證校準 | 有合法且適當的真實學習成效資料可供評估 | 已完成[合成敏感度分析](docs/REVIEW-INTERVAL-EVALUATION.md)；真實資料須能支持排程比較及個人化效果才調整預設 | 維護者 | [評估報告](docs/REVIEW-INTERVAL-EVALUATION.md) |
| 補驗 Safari／Windows WebKit 媒體與 macOS 4 GiB 硬限制 | 目標使用者實際用到 Safari 或 macOS 轉錄，或 macOS 出現可行的整組記憶體限制手段 | 對應實機（或 runner）測試留下 run id 與結果；通過才可從「已知限制」移除 | Claude Sonnet | [驗收清冊](docs/ACCEPTANCE.md) |

## 刻意不做

| 不做什麼 | 理由 | 什麼情況下重新考慮 |
| --- | --- | --- |
| 公開部署或啟用 GitHub Pages | `learnerId`／`subjectId` 與 IndexedDB 只是瀏覽器端邏輯隔離，沒有帳號級授權與加密 | 後端授權與隱私審核完成 |
| 把真實家人教材、作答或憑證提交 Git，或用它們測試 | 公開 repo；測試一律用合成資料 | 不會 |
| 宣稱 1／3／7／14 天複習間隔是最佳策略 | 尚無真實學習成效校準 | 見中期「複習間隔實證校準」 |
| 為已知限制（千輪 OCR 記憶體成長、完整 OS 程序覆蓋）繼續追查 | 2026-12-06 維護者調整 P0 範圍時明確排除 | 目標使用情境變更（例如多人共用主機） |

## 維護方式

做完一項，就在同一個 commit 刪那一列並更新「現況」的日期與 SHA；完成前跑 `npm ci`、`npm test` 與所有 `src/*.js`、`tests/*.js` 的 `node --check`（[AGENTS](AGENTS.md)）。艦隊側用 `python -m fleet_ops audit` 檢查本檔有沒有跟上工作。
