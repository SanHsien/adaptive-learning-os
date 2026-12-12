# LearnForge repository review

## 2026-12-12｜Linux cgroup 測試競爭

CI 48962325060 的 watchdog 回歸在 PID marker 尚未寫完時讀到空字串；修復 d198113 改為暫存檔寫完後原子替換。Windows 語法檢查通過，Linux delegated cgroup 實測待新 CI。

## 2026-12-12｜P4 家庭匯入與授權資料讀取

監護人指派回歸修正（8ad09c3），CI 48957544026、CodeQL 48957543970 通過。家庭匯入（95f8211）驗證 owner 授權、同名隔離、RLS、撤權及交易回滾，CI 48958929580、CodeQL 48958929538 通過。新增指定家庭／學習者／科目的唯讀 API，Node 73/73 通過；此版遠端 CI 待驗證。

## 2026-12-12｜P4 科目建立

新增 009 migration、科目建立 API 與 HTTP／SQL 授權回歸（5c6aaeb）；CI 48955424377、CodeQL 48955424339、freshness 48955424379 通過。

撤權交易在 010 migration 統一帳號鎖順序並於鎖定後重新檢查 actor session；新增雙連線 stale-owner 回歸（3b22331，2026-12-12），CI 48955772297、CodeQL 48955772246 通過。

## 2026-12-12｜P4 家庭成員邀請

撤權修復 2846bd7：PostgreSQL CI 48953091014、CodeQL 48953091028、dependency freshness 48953091053 通過。008 migration 修正邀請帳號鎖順序、阻擋重複有效邀請，新增跨家庭及目標帳號接受測試。Node 66/66 通過；141424a 的 PostgreSQL CI 48954673390、CodeQL 48954673406、dependency freshness 48954673356 均通過。補充資料存取交易、參數綁定與回滾回歸。

## 2026-12-12｜P4 Session 原子輪替

修復 OIDC callback 分開核發及撤銷 session 的交易一致性問題（`f571927`，2026-12-12）。PostgreSQL 單一交易輪替，失敗回滾、已撤銷 token 重放拒絕及最小權限回歸；Node 62/62、CI 48942267244、CodeQL 48942267188、dependency freshness 48942267259 通過。雙連線競爭測試（`e573270`，2026-12-12）CI 48943791314、CodeQL 48943791343、dependency freshness 48943791395 均成功；完整撤權待驗收。失效 cookie 登入復原修復（`58894ca`，2026-12-12），callback 綁定登入開始的 cookie，保留活躍 session 的原子輪替。

## 2026-12-11｜P2 與維護文件

P2 `b27e149` 已交付：知識點、題庫、逐題複習、錯題本與掌握證據。既有紀錄為 Node 42/42、Chrome 合成資料驗收、CI 48803470334 與 CodeQL 48803470348 成功。README 精簡啟動入口，轉錄細節移至 [TRANSCRIPTION](docs/TRANSCRIPTION.md)，新增 [CHANGELOG](CHANGELOG.md)。完整備份已加入；Node 44/44、Chrome 合成資料匯出、還原、跨人隔離、題庫引用與雜湊竄改拒絕通過。2026-12-11 修復舊版教材歷史引用無法再次匯入的問題（`fb49732`）。完整備份 CI 48806884218、CodeQL 48806884303 均成功，耗時分別 40、64 秒。工作流程成本檢視完成：13 個 workflow 中，CI、CodeQL、dependency freshness 已有併發取消機制；其餘 10 個平台或影音專項驗收僅手動觸發。保留既有觸發條件與安全檢查。12 月 9 日 freshness 48295807877 警示 CodeQL Action v4.39.5，已更新至 v4.39.6 的固定 commit；維護提交 `70330fc` 的 CI 48807861537、CodeQL 48807861515 與 dependency freshness 48807861615 均成功。


## 2026-12-06｜目前審查（基準 24aeab0）

| 優先級 | 發現與處置 |
| --- | --- |
| P1 | `package.json` 原預設 npx 靜態服務未明確綁定 loopback，且可能提供 repo 根目錄內容。改採既有 `tools/local_server.py` 的 loopback 與靜態資源白名單，避免臨時下載未固定版本的 http-server；舊 localhost origin 已提供 opt-in 匯出遷移入口，合成資料 Chromium 實測完成（2026-12-06，`d66ab42`）。 |
| P1 | `src/material-import.js` 的 PDF/DOCX 檔案與文字輸出限制不能單獨證明解壓及解析期間資源有界。已加入 PDF 圖像及文字限制（2026-12-06，`6175cc0`）和 DOCX ZIP 展開限制（`91ad4a5`）；DOCX 負向回歸已有證據，PDF 專項 Chromium 3/3（正常、101 頁、十萬字元）及 Node 38/38，取消錯誤修復 `4c46ebd`（2026-12-06）。 |
| P1 | 程序隔離、OCR 壓力與異常退出暫存復原已有代表性實測，詳見驗收清冊；macOS 硬記憶體限制、通用 POSIX 逃逸、長期 OCR 硬上限、OS 永久拒絕及實際斷電維持已知限制。 |
| P2 | dependency freshness workflow 原硬編碼 repo 名稱，改採 GitHub 提供的 `GITHUB_REPOSITORY`。 |
| P2 | 品牌改為 LearnForge，保留舊 IndexedDB、備份 schema 與轉錄目錄識別碼；README、ROADMAP、SECURITY 與架構文件同步。 |

2026-12-06：品牌、啟動入口及相依檢查修正 commit `0d75cc6b60152fcda3f3b4f3f95c5a231c42b8be`。Node 36/36、freshness 19/19、HTTP 33 通過、10 略過，npm audit 0。HTTP 回歸另有受控程序回收未確認警告。

新增發現：`SimpleHTTPRequestHandler` 原繼承的 HEAD 未套用 GET 白名單及 Host 檢查，可能暴露非公開檔案存在與大小。統一 GET/HEAD 存取控制，並禁止 HEAD 取得 session。修復 commit `39d9a5396e96f9bca2575c412ff08d45d9ddfcac`（2026-12-06）；專項 1/1、HTTP 回歸 33 通過及 10 略過。

2026-12-06：修正教材副檔名繼承屬性（`16d68ca`），更新 Mammoth 1.13.1（`915e08d`）。

後續工作以 [ROADMAP](ROADMAP.md) 為準，既有修復紀錄如下。

## 2026-12-06｜LearnForge 名稱查核

公開市場已存在同名教育軟體： [LearnForge Academy](https://learnforge.academy/)（Moodle AI 教材）、[LearnForge.net](https://learnforge.net/)（自適應程式課程）、[GetLearnForge](https://www.getlearnforge.com/)（文件轉訓練）。名稱具實質混淆風險，暫保留為原型代稱，商業發布前須重新評估命名。

官方檢索入口：[台灣 TIPO](https://cloud.tipo.gov.tw/S282/S282WV1/)、[美國 USPTO](https://tmsearch.uspto.gov/search/)、[WIPO](https://www.wipo.int/en/web/global-brand-database)。已查核公開入口及市場使用，尚未取得官方個案檢索結果，不能判定商標權利狀態或註冊可用性。正式發布前須查核相同及近似文字、指定商品服務（尤其第 9、41、42 類）及權利狀態；本紀錄非法律意見。

2026-12-06 補充查核：近似文字 LEARNFORCE 的第三方個案索引包括美國申請序號 [79177627](https://trademarks.justia.com/791/77/learnforce-79177627.html) 及 [97917706](https://uspto.report/TM/97917706)。這些是待核對的線索，不代表現行權利狀態已獲官方確認。直接存取 USPTO TSDR 個案路徑分別回傳 HTTP 404、403；TIPO 入口回傳 HTTP 200，但未取得個案結果。官方檢索限制仍存在，不可據此推論無同名商標。依已記載的同名教育產品，建議商業發布前另選名稱並完成新名稱的正式查核；現階段保留原型代稱。

2026-12-06：以 USPTO TSDR 官方 API 個案端點 `https://tsdrapi.uspto.gov/ts/cd/casestatus/sn{serial}/info.json` 查詢上述兩筆序號，均回傳 HTTP 401，未取得官方個案資料。市場初查已識別同名及近似名稱風險，正式權利狀態仍須於商業發布前另行查核。

## 歷史修復紀錄

2026-12-05：修復 POSIX supervisor 遭遇訊號拒絕時清理執行緒提前退出的問題；修復 commit `a54de05131da9b44757d15369007c5e88dfcdaae`。macOS ARM64 run 47513241851 的暫時性拒絕重試及永久拒絕所有權保留測試均通過；永久拒絕仍需外部清理。

2026-12-04：修復 Windows 登記暫存目錄清理時未重新核對身分及 ACL、深層 junction 隔離，以及最終 rmdir 失敗後的標記復原。修復 commit：4253a775bf53eab12a831075ac47c2592539e23e。Windows boot cleanup 回歸 13 通過、11 POSIX 略過（chunk 4a60c4）；實際斷電及 POSIX 回歸仍待驗收。

2026-12-04：修復 Linux 正常退出及 watchdog 清理順序可能提前移除暫存所有權標記的問題；修復 commit：dbdbac253d970246a7346c80bb11fa9ac812eded。CI 84 通過、15 略過（run 47193400962），新增兩項清理回歸通過；實際斷電仍待驗收。

2026-12-03：修復非 Linux POSIX 部分 HTTP 上傳宿主強制退出後暫存目錄缺乏獨立清理所有者；修復 commit：60aa3545e4f3b78370f35bfb75fe7cf65855a203。macOS ARM64 實測 24 通過、7 略過（run 46952009742），包含部分上傳異常退出與無關目錄保留。活動轉錄子程序群組異常退出已另修復（commit f6eb898412e30c867dc453a365a9c43aa065bf21，2026-12-03），macOS ARM64 run 46954194095 實測 25 通過、7 略過，涵蓋宿主異常退出及父程序先退出後的後代清理。完整 HTTP 活動轉錄異常退出整合測試已通過（2026-12-03，測試 commit a60271347af7687b71a32f5b912ccb7af292154b，run 46955290992，26 通過、7 略過）。

2026-11-29：修復 Windows HTTP 宿主強制退出後暫存教材殘留，修復 commit：91471477e9ce62785d02e92cdd0c40be4f9199b1。合成部分上傳及活動轉錄異常終止回歸；完整本機回歸 120 通過、1 POSIX 跳過。

2026-11-29：修復持續慢速上傳可長期占用工作槽，新增 300 秒總時限及實際 HTTP 回歸，修復 commit：7ccc30586ca582c4f7245fb22a9526b27629024a。完整回歸 118 通過、1 POSIX 跳過。

2026-11-29：修復服務關閉時停滯上傳阻塞清理，修復 commit：27298f309a6409072dd8ec6e5b4ca97b49557c9f。實際 HTTP 部分 WAV 上傳、取消回應及暫存清理回歸通過；完整回歸 116 通過、1 POSIX 跳過。持續慢速傳輸仍待驗收。

2026-11-29：修復正常 HTTP 服務關閉先於活動轉錄清理完成的競態；修復 commit：a2697cf51b65293860c37273a637b962bc96369c。新增真子程序及暫存目錄回歸，完整本機測試 115 通過、1 POSIX 跳過。強制宿主退出與慢速上傳仍待驗收。

2026-11-29：修復獨立教材評測繁簡字等價映射缺漏；修復 commit：f1a05eee3d56d1300cad9f5554da8d68c6b98e86。保留實際誤辨與時間門檻，Turbo 實測 5/6，完整回歸 113 通過、1 POSIX 跳過。


2026-11-29：修復無標點的獨立字幕算式串接誤判；修復 commit：17b63b8ac721b3dea8ac50e23b82def426cb15f9。專項 11/11、完整回歸及 Medium heldout GPU 6/6；原教材矩陣與自然人聲仍待驗收。

2026-11-29：修復兩支 Whisper 評測將部分算式子字串誤判為正確的問題，加入完整數值邊界與負向測試；修復 commit：017fc379e1234a4e881171caa116f379f732c057。專項 10/10、完整回歸通過（1 POSIX 跳過）；真模型須重新評分。

2026-11-29：修復 Whisper 評測語音選取失敗後靜默回退及重複樣本計入問題；修復 commit：d084ceecd9b185216f69fa16531b27da6d0aeaee。無效語音實機負向測試與重複音訊回歸通過，獨立中文聲線品質仍待驗收。

2026-11-29：修復服務關閉時未保留終止失敗的活動程序、並行 communicate 風險與無警告問題；修復 commit：c5d068b823794260c68908e5d5a55523f0ab44b2。受控失敗及回收順序回歸通過，實際 OS 拒絕終止仍待驗收。

2026-11-29：修復轉錄清理失敗時遺失程序識別及未確認終止卻回覆成功的問題；保留失敗程序，關閉時重試，拒絕後續轉錄。另對早期 HTTP 上傳拒絕加入有限 socket drain，緩解偶發 WinError 10053。修復 commit：c0af4f86c297cd080be66fe66bebcee6a525d578。受控失敗回歸已執行；實際 OS 拒絕終止與長期連線穩定性仍待驗收。

2026-11-28：修正批次 Whisper 零長度字幕造成長影音轉錄失敗；保留辨識文字並延伸至模型回傳時間點。60 分鐘正式 worker 與短合成中文品質測試通過，代表性品質及修正版瀏覽器長影音仍待驗收。修復 commit：481db1b6e3aa7935a4652f2bc2f112129e227cbd。

2026-11-28：修復 OCR Bitmap、Canvas 與 PDF 頁面資源未及時釋放的問題，取消時等待 PDF render 結束再清理。Node 36/36、Chromium E2E 及同一 context 三輪 20 頁合成掃描匯入通過；活動峰值與更長期穩定性待驗收。修復 commit：766391d8bfa5625189f772a587ee30c5d6677178。

2026-11-28：OCR Worker 終止時原辨識 Promise 可能懸置；以取消訊號結束等待並於 finally 清理，回歸測試模擬永不結束的辨識 Promise。Node 35/35、Chromium 完整 E2E exit 0。修復 commit：943737924e78593bbb35250333aab7f5ac5ce8e2。

2026-11-28：修正分段字幕重疊及越界時間碼（0ef1fe8），新增毫秒精度負向測試與短 MP4/WebM 真模型驗收。Node 35/35、Python 37 通過及 1 POSIX 跳過；首次一小時 GPU 時間軸驗證失敗，修正後複測尚待結果。

2026-11-28：修復長音訊整段 Whisper 推論的記憶體配置問題，改用 120 秒分段並保留全域字幕時間軸（8607170）。CPU 3600 秒分段後仍逾時，RTX 3060 真模型 30 秒工作程序通過；完整 3600 秒 GPU 結果待確認。Node 35/35、Python 35 通過及 1 跳過、語法及 diff 檢查通過。固定分段可能切斷語句，須人工校對。

2026-11-28：新增 MP3 首個 MPEG Layer III 音框 Xing/Info 宣告位元組數檢查及 ID3 長度檢查。合成 MP3 含 ID3 與無 ID3 的正常檔均可解碼，完整封包邊界截斷於模型建立前拒絕且無 SRT；無 Xing/Info 的正常檔仍可解碼。無宣告總長度或宣告不準確的 MP3 仍可能漏判，未宣稱完整性保證。Node 35 項通過、npm ci 與語法檢查通過；Python 轉錄 15 項通過，HTTP 套件首次全跑有 WinError 10053，獨立重跑 19 項通過、1 項 POSIX 跳過。

2026-11-28：新增 WebM EBML 頂層元素宣告長度檢查，保留合法未知長度 Segment。實測 PyAV 16.1.0 合成 Opus WebM 截半原可回傳 16536 樣本，修正後於模型建立前拒絕且無 SRT。正常 WebM 解碼及未知長度標頭測試通過。MP3 截半原可回傳 15760 樣本，尚待處理；未知長度 Segment 的內部截斷仍可能無法辨識。Python 33 項通過、1 項 POSIX 跳過，Node 35 項通過，npm ci、語法及 diff 檢查通過。前版 69e51bd CI/CodeQL 成功，未解決警示 0 項。

2026-11-28：新增 MP4/M4A ISO BMFF 頂層區塊長度檢查，支援 32-bit、64-bit 延伸及合法延伸至 EOF 的區塊。合成 faststart AAC 於完整封包邊界截斷時，拒絕於模型建立前且不產生 SRT；正常檔案可解碼。Windows Python 31 項通過、1 項 POSIX 跳過，Node 35 項通過，npm ci、語法及 diff 檢查通過。前版 6546794 CI/CodeQL 成功且未解決警示 0 項（前輪查證）。頂層長度一致或 EOF 區塊仍可能存在無法偵測的截斷；MP3/WebM 與完整一小時真模型推論待驗收。

2026-11-28：新增 RIFF/WAVE 宣告長度檢查。合成 PCM WAV 在完整封包邊界截斷時，PyAV 19.0.2 原先無損毀標記且仍回傳部分音訊；修正後於模型建立前拒絕，未產生 SRT。Windows PyAV 16.1.0（與 CI 固定版本相同）Python 29 項通過、1 項 POSIX 跳過；Node 35 項通過、語法檢查通過。前版 c876d59 CI 與 CodeQL 均成功、未解決警示 0 項。其他容器的無標記截斷及完整一小時真模型推論仍待驗收。

2026-11-28: Reject the first audio stream if PyAV flags a corrupt packet or frame before model construction or SRT creation. A truncated synthetic PCM WAV regression and existing compressed audio, multiple audio track, and one-hour decode boundary tests passed. Windows Python 29 passed / 1 POSIX skip; Node 35 passed; JS syntax and diff checks passed. Silent truncation without decoder corruption flags and full-hour real-model inference remain unverified.

2026-11-28: CodeQL #2, #3, #10: request extensions select server-owned literal filenames in a temporary directory. #4, #5: preview uses validated MIME types and browser-generated blob URLs. #6: malformed subtitle markup cannot retain literal angle brackets. Regression: Node 35 passed; Python 29 passed, 1 POSIX skip; both Chromium synthetic browser suites passed. GitHub reports all six original alerts fixed on 2bc8199. Follow-up #11 flagged the subtitle regex; the revised parser splits and filters delimiters before joining, including removal of literal mathematical angle signs. Node 35 passed and Chromium browser smoke passed for the revised parser; GitHub CI and CodeQL succeeded on da692fb; all 11 historical alerts are fixed.

Fix commit: 190127601c137da02b0169a459f1e82a1ee3f7bd; date 2026-11-28. Follow-up #11 fix commit: a574d3e881f260f252b8b917fcfdd9698cf0bd1f; date 2026-11-28.

Corrupt audio rejection fix commit: 332f2669f880b200f46ce299edb7409a8cc3805b; date 2026-11-28.

RIFF truncation fix commit: f7831bb0e9e9177151253669dab804ee4a68353f; date 2026-11-28.

ISO BMFF truncation fix commit: 7bc82b1f714028287a81f62d116e186d6b0b6d95; date 2026-11-28.

WebM truncation fix commit: 26991658df82edd8542a7cac3d8b06a54f17a041; date 2026-11-28.

MP3 truncation fix commit: e2cdbb2afea9558fc65c5d27861aa64811c13872; date 2026-11-28.
2026-11-30：修復批次 Whisper 最後短音訊落在 30 秒 padding 尾段時產生零長度字幕的問題；保留文字並附於前一有效字幕，不延長時間碼，超出 padding 或其他無效時間碼仍拒絕。修復 commit：8a8c448。聚焦測試 23/23；Medium CUDA 批次 3600 秒合成音訊 PASS，194 cues、末段 3599.988 秒。
2026-11-30：修復 Windows GPU CIM 記憶體取樣暫時逾時或命令失敗導致整體長影音 smoke 中止的問題；將取樣失敗獨立計數並允許後續取樣恢復，仍要求至少一筆有效 GPU counter rows。修復 commit：7796df7。專項測試 4/4；3600 秒 Medium CUDA 批次實測 PASS，GPU 170 次取樣、164 次有資料、2 次錯誤。

2026-11-30：Linux Whisper CPU 雙執行緒曾觸及 cgroup PID 限額，改為正式預設單執行緒，修復 commit：cea221e52315c21ce800bde2f0b9d32346ffabdf。3600 秒正式 HTTP 等效設定實測 run 46454486700 成功，pids.events max=0、OOM=0、cgroup 清理成功；未設定旗標的預設分支由單元測試覆蓋。

2026-12-01：Tesseract 語言模型初始化失敗時 Promise 懸置及 Worker 殘留，修復 commit b89a9a7；Chrome HTTP 404 回歸（aa48cc）確認拒絕、零 Worker、零未捕捉頁面錯誤，解除攔截可重新辨識。初始化逾時、取消及長時間資源穩定性仍待驗收。

2026-12-01: OCR initialization cancellation and deadline cleanup fixed in 475258b; Chrome abort, timeout, HTTP 404 and retry passed (829025). Long-duration resource stability remains open.

2026-12-01: ARM64 diagnostic strace without native stack support previously prevented worker startup. Fix commit d1f6599; run 46667740621 completed with failed clone tracing and cgroup cleanup. Native stack attribution remains unavailable.

2026-12-01: OCR Canvas GPU image-cache retention mitigation, fix commit 7f5a4649a34cfe6cf405702a3255b291d129a522. Paired Chrome synthetic diagnostic and focused OCR/browser regressions support the willReadFrequently option; sustained PDF stress and renderer growth remain open. See docs/ACCEPTANCE.md.

2026-12-03: Linux WebKit OCR exit smoke initially targeted the Bash launcher, orphaning MiniBrowser and its two sampled children (run 46931301794). Fixed in efcc83011e894f282661a670b6b8058234b58cc0; run 46931841410 confirmed MiniBrowser termination and 4/4 sampled identities exited in 0.079 s, with all three engine jobs successful. Shell-only termination and exhaustive process-tree coverage remain separate open cases.

2026-12-04：直接 POSIX worker setsid 逃逸清理修復 commit da6d49f；macOS ARM64 run 47148696887 的直接 worker 檔案鎖釋放回歸通過。未受 Sandbox 約束的後代逃逸仍可重現，正式轉錄入口子程序隔離回歸測試（commit d3c655f、run 47150035320）通過；短音訊真實 Whisper 相容性已實測（時間軸浮點數修復 commit def180d，2026-12-04，run 47153083478）；一小時推論及記憶體硬限制尚待驗收。

2026-12-04：修復 vendored OCR Worker 終止時未拒絕待處理工作、未清除原生事件處理器及公開 Worker 引用的問題；修復 commit：aa5e14bbc79b86fd80014e5cb9b464d26040959c。Chrome 真實辨識工作送出後終止、重複終止及終止後呼叫回歸均成功；完整 300 輪仍有 renderer 私有記憶體增長，詳見驗收紀錄。

2026-12-04: Fix commit de030ea6ec99477111424b077838ea7611337226 avoids reverse DNS during numeric loopback server startup. macOS CI run 47200156977/job 144589282694 showed socket.getfqdn blocking HTTPServer.server_bind; focused Windows regression passed (chunk c8a456, 1 test). macOS retest pending.

2026-12-04: macOS ARM64 server-only acceptance run 47201583328/job 144594407878, SHA 630dc64b407df85d4fb6c6acbaead0b7333f6c35, succeeded: server tests 39 (31 passed, 8 skipped, 8.578 s); boot cleanup 11 (10 passed, 1 skipped, 0.645 s), including actual CLI startup with simulated boot identity and concurrent startup recovery. Windows server tests 39 (33 passed, 6 skipped, 16.428 s, chunk e8d18e). The reverse-DNS regression is covered. macOS RLIMIT_AS still returns errno 22; no 4 GiB group memory cap or actual reboot/power-loss evidence. Real Whisper job skipped by server_only.

2026-12-04：工作區非同步載入期間可能顯示舊教材或版本；延後顯示並使 E2E 等待教材與版本一致。修復 commit：6cf4cc290f26d7e0ec75bc3144eb196942429d77。三瀏覽器合成 E2E 詳見驗收紀錄。

2026-12-04：修復 `refreshSubjects()` 非同步回應競態，避免舊學習者科目清單覆寫新選取者；穩定瀏覽器 smoke 的教材保存完成判斷，並修復 Windows PID marker 建立與寫入之間的測試競態。修復 commit：b49df2bc5302b3f3660c589ff77e637082e60e83。

2026-12-05：macOS WebKit MP3 於固定 video 元素時間停滯，改依已驗證 MIME 選擇原生 audio/video 並防止舊元素錯誤事件污染目前預覽。修復 commit `ba01374cd1b6383f05a932b39555028a8931bb3f`。Windows Chromium、Firefox 各 5/5 播放及科目切換清理通過；macOS ARM64 Playwright WebKit 27.2 複驗 run `47470225227` / job `145516739012`（`74971d1`）5/5 實際播放及清理成功；Safari 品牌瀏覽器與 Windows WebKit 解碼仍待驗收。

2026-12-05：修復 macOS OCR workflow 在 full 模式以 `set -u` 展開空 Bash 陣列而於 OCR 啟動前退出（run `47495404654` / job `145597268042`，exit 1）；改用非空 positional parameters，修復 commit `d1fc671`。Git Bash 的 full/preprocess/init 三組參數測試通過；macOS 完整 OCR 複驗仍待執行。

2026-12-05：修復 macOS OCR 崩潰診斷報告未限定取樣 PID 及未處理雙 JSON IPS 格式的問題，修復 commit `cbc4595`。報告讀取限定 PID、時間、大小與欄位；實機崩潰尚未取得可用報告，完整程序覆蓋與 PID 重用限制仍待確認。

2026-12-05：修復 ARM64 固定音訊重建雜湊不符，明確採 float64 stereo mean 與 PCM16 ties-to-even rounding。修復 commit `fad8676`；Linux ARM64 與 macOS ARM64 在 run `47508263166` 以原始固定雜湊取得正式 HTTP 成功。


2026-12-05：修復 macOS 瀏覽器原生程序取樣以模糊路徑比對可能誤計無關程序的問題；修復 commit `5f549f198cb798bbbd8d23087fabaf7f33de0787`。改用版本化安裝根目錄或 .app 邊界、區分後代與安裝輔助程序；聚焦測試 2/2，macOS WebKit run 47511786073 取樣到 3 個非後代輔助程序，5 個取樣身分均退出。完整 OS/XPC 覆蓋仍待驗收。
