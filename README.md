# LearnForge · 學習工坊

**Local-first adaptive learning workspace**｜繁體中文、預設無需 AI API，為每位學習者及科目管理教材、作答、掌握證據與複習排程。P0 單機原型已依限定範圍結案；安全補驗收見 [ROADMAP](ROADMAP.md)。

專案規劃與驗收：[ROADMAP](ROADMAP.md) · [更新紀錄](CHANGELOG.md) · [架構](docs/ARCHITECTURE.md) · [驗收清冊](docs/ACCEPTANCE.md) · [安全界線](SECURITY.md) · [代理工作規則](AGENTS.md)

## 立即使用

安裝 Python 3 後，在專案資料夾執行 `python tools/local_server.py`（亦可使用 `npm run serve`），以瀏覽器開啟 `http://127.0.0.1:4173`。服務僅綁定 loopback，且限制可讀取的網站資源。若舊資料儲存於 `http://localhost:4173`，先關閉一般服務，以 `python tools/local_server.py --legacy-export` 暫時啟用舊來源的靜態頁面，使用原瀏覽器設定檔開啟 `http://localhost:4173`，逐科匯出 JSON；切換至 `http://127.0.0.1:4173` 逐科匯入並核對，再關閉服務並以一般模式重啟。不同 origin 的 IndexedDB 不共用；此模式不提供舊來源的轉錄 API，也不刪除原資料。品牌改名保留原有資料庫與備份識別碼。請勿用 `file://` 開啟（部分瀏覽器會限制 ES modules）。

1. 新增家人並選取。
2. 新增科目並選取。
3. 貼上該科教材，或選擇 TXT、Markdown、CSV、PDF、DOCX 預覽擷取文字後點「儲存教材」。檔案內容不會自動送至外部服務。
4. 選擇 ChatGPT、Gemini 或 Claude，按需勾選教材及最近作答與本機診斷摘要（僅已作答觀念的分類數量，不含未選題庫內容），預覽完整指令並逐次同意後複製，自行貼到所選平台；也可使用已設定的選用 API 直接取得回答並選擇續接對話。預設不含教材、作答或學習者姓名。
5. 新增知識點及所屬題庫題目，點選題目練習，或自由登錄題目。填寫作答、提示次數及結果後，系統更新掌握證據與複習日期。待複習與錯題本依同題最新紀錄列出，點選即可重練。 自適應診斷依知識點的最新題庫作答區分待驗證、答錯、提示後答對、退步、獨立回憶與遷移應用，優先推薦需要補強的題目；這是本機規則判斷，並非 AI 評分。
6. 定期「匯出加密備份」保存所有學習者及科目（AES-256-GCM，原始資料上限 32 MB）。設定至少 12 字元的高強度密碼並另外保管，遺失無法還原。亦可明確選擇未加密完整備份或單科匯出，請妥善保管。還原支援兩種完整備份格式，新增獨立副本，不覆寫現有學習空間。

## 資料隔離與安全邊界

- `learners`、`subjects`、`attempts` 分開儲存；每筆科目隸屬唯一學習者，作答按 `learnerId:subjectId` 索引，寫入前驗證歸屬。
- 顯示與匯出只查目前的學習者及科目。切換選擇會清空目前作答清單。
- **目前是同瀏覽器下的邏輯隔離，並非帳號登入、權限隔離或加密**。共用同一台電腦的人仍可能切換查看其他家人的資料；不適合保存敏感紀錄。
- IndexedDB 儲存在該瀏覽器、該網站來源；清除網站資料、無痕瀏覽或換裝置可能遺失紀錄。請定期匯出備份。
- 教學提示詞只放目前學習空間的資料；複製後自行貼到平台；啟用直接 API 時須預覽完整文字並逐次同意，請先檢查內容。
- 原型不連結 GitHub 帳號、不提供跨裝置自動同步；AI API 預設停用。

## 功能邊界及後續教材

目前支援**貼上純文字或從本機匯入 TXT、Markdown、CSV（1 MB 內）、PDF、DOCX（8 MB 內）**，擷取結果以十萬字元為上限。PNG、JPEG、WebP（8 MB 內）可暫時預覽、按「本機 OCR 辨識繁體中文」及人工校對；原圖不會保存或備份。PDF 文字頁直接解析，無文字層的掃描頁以本機 OCR 擷取（每份 PDF 至多 20 頁需 OCR，總頁數最多 100 頁）。首次辨識可能需要額外載入本機語言模型；辨識結果可能出錯，必須校對後明確按「儲存教材」。MP3、WAV、M4A、MP4、WebM（100 MB 內）可暫時播放並**人工輸入逐字稿**；啟動已安裝 Whisper 依賴的本機 Python 服務後，也可用測試版「本機一鍵轉錄」產生草稿。原始影音不會永久保存。PDF、Word、OCR 引擎與繁體中文模型均隨專案提供，不需要外部 OCR API。舊式 `.doc` 請先轉存 `.docx`；**影音轉錄為 P0 部分驗收的本機測試版，須人工校對；平台限制見 [ROADMAP](ROADMAP.md) 及[驗收清冊](docs/ACCEPTANCE.md)**。每次儲存會產生新教材版本，保留舊版全文、來源、SHA-256 與確認狀態；單科及完整 JSON 備份皆包含版本歷程、知識點、題庫及其作答關聯，舊單科備份亦可匯入；升級前未保存的教材全文無法還原。

目前的「答對／需補強」是使用者自評，不是 AI 自動批改。掌握層級是簡單證據標示，不是經校準的能力百分比。題庫題目以題目 ID 識別，自由練習及舊紀錄以正規化文字識別。知識點統計各題最新作答的無提示答對、變形應用及待補強證據。題庫學習進度儀表板呈現目前科目各題最新結果（獨立回憶、變形應用、提示後答對、需補強、尚未作答）；歷史最高學習證據另行顯示，自由練習仍列入歷史紀錄。同一題連續無提示答對，依序安排 1、3、7、14 天；答錯或使用提示則回到 1 天。複習間隔已進行[合成時間序列敏感度評估](docs/REVIEW-INTERVAL-EVALUATION.md)，目前保留預設，尚無真實學習成效校準。

## 開發與測試

安裝 Node.js（供測試使用）及 Python 3，於專案根目錄執行：

```powershell
npm ci
npm test
npm run serve
```

### 選用 AI 家教（開發中）

在啟動本機服務前，於伺服器程序環境設定 `LEARNFORGE_TUTOR_ENABLED=1`，以及所選供應商的 API key 和模型名稱：`OPENAI_API_KEY` / `OPENAI_MODEL`、`ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL`、`GEMINI_API_KEY` / `GEMINI_MODEL`。只須設定使用的供應商；憑證不得放入前端、Git 或備份。啟動後，選擇平台、輸入問題、檢視完整提示詞並逐次同意才可傳送。每次請求可另外勾選納入最近四輪問答，須再次預覽及同意。問答暫存於頁面記憶體，切換學習者、科目、平台或資料選項時清除，也可手動清除；重新載入後不保留。提示詞上限 24,000 字元；第三方可能收費及保留資料，送出後不能撤回。API 回覆品質與真實供應商連線仍待評量；手動複製功能照常可用。

### 本機教材語意搜尋（開發中）

選配本機 ONNX 模型：安裝 `onnxruntime`、`tokenizers`、`numpy`，準備相容的 multilingual E5 模型目錄（`tokenizer.json`、`model.onnx`），以 `python tools/local_server.py --semantic-model-dir <模型目錄>` 啟動。模型須由使用者事先取得，服務不會下載模型或將教材送往外部。搜尋僅使用目前科目已儲存的教材（最多 100,000 字元）；中文最低餘弦相似度為 0.85，且保留距最高分 0.015 以內的候選；模型版本與合成測試見 [P3 評量](docs/P3-EVALUATION.md)，62 筆中文合成查詢完整匹配 47/62，Chrome 合成資料隔離驗收通過；品質仍待擴充評量。

Windows 可直接執行 `python tools/local_server.py` 啟動同一服務。可選用的本機 Whisper 依賴、CLI、平台限制及合成資料驗收指令集中於 [本機影音轉錄與診斷](docs/TRANSCRIPTION.md)。瀏覽器功能測試使用 `python tools/browser_smoke.py`（需 Playwright、Pillow 與 Chrome）。

## 部署

目前禁止啟用 GitHub Pages 或公開部署；GitHub Pages 不提供家人的私人登入權限。若要實際讓多位家人各自在不同裝置操作、彼此不可查看學習資料，目前已提供本機加密備份、PostgreSQL 身分與授權基礎及開發版 OIDC 登入服務與 RLS 唯讀 scope API，仍需完成同步、寫入授權及安全審查；**不得將本機 IndexedDB 的邏輯隔離誤認為安全隔離**。

---

[![Support me on Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/SanHsien)
