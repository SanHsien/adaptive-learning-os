# 安全與隱私界線

## P0 結案安全限制（2026-12-06）

[ROADMAP 的 P1](ROADMAP.md) 已完成代表性補驗收：程序與資源隔離、暫存復原及不可信輸入；保留平台限制。公開部署前仍需帳號授權及隱私治理。

單機原型的驗收範圍見 [ROADMAP](ROADMAP.md) 與[驗收清冊](docs/ACCEPTANCE.md)。macOS 4 GiB 硬記憶體限制、通用後代逃逸、永久 OS 終止拒絕、實際斷電與窮舉復原情境不納入 P0 驗收；仍有資源耗盡、殘留程序及暫存資料風險。既有保護、拒絕後續轉錄及人工清理要求仍適用。原型不得用於敏感教材、共享主機或公開部署。


2026-11-28：新增 MP3 首個 MPEG Layer III 音框 Xing/Info 宣告位元組數檢查及 ID3 長度檢查。合成 MP3 含 ID3 與無 ID3 的正常檔均可解碼，完整封包邊界截斷於模型建立前拒絕且無 SRT；無 Xing/Info 的正常檔仍可解碼。無宣告總長度或宣告不準確的 MP3 仍可能漏判，未宣稱完整性保證。Node 35 項通過、npm ci 與語法檢查通過；Python 轉錄 15 項通過，HTTP 套件首次全跑有 WinError 10053，獨立重跑 19 項通過、1 項 POSIX 跳過。

2026-11-28：新增 WebM EBML 頂層元素宣告長度檢查，保留合法未知長度 Segment。實測 PyAV 16.1.0 合成 Opus WebM 截半原可回傳 16536 樣本，修正後於模型建立前拒絕且無 SRT。正常 WebM 解碼及未知長度標頭測試通過。MP3 截半原可回傳 15760 樣本，尚待處理；未知長度 Segment 的內部截斷仍可能無法辨識。Python 33 項通過、1 項 POSIX 跳過，Node 35 項通過，npm ci、語法及 diff 檢查通過。前版 69e51bd CI/CodeQL 成功，未解決警示 0 項。

2026-11-28：新增 MP4/M4A ISO BMFF 頂層區塊長度檢查，支援 32-bit、64-bit 延伸及合法延伸至 EOF 的區塊。合成 faststart AAC 於完整封包邊界截斷時，拒絕於模型建立前且不產生 SRT；正常檔案可解碼。Windows Python 31 項通過、1 項 POSIX 跳過，Node 35 項通過，npm ci、語法及 diff 檢查通過。前版 6546794 CI/CodeQL 成功且未解決警示 0 項（前輪查證）。頂層長度一致或 EOF 區塊仍可能存在無法偵測的截斷；MP3/WebM 與完整一小時真模型推論待驗收。

2026-11-28：新增 RIFF/WAVE 宣告長度檢查。合成 PCM WAV 在完整封包邊界截斷時，PyAV 19.0.2 原先無損毀標記且仍回傳部分音訊；修正後於模型建立前拒絕，未產生 SRT。Windows PyAV 16.1.0（與 CI 固定版本相同）Python 29 項通過、1 項 POSIX 跳過；Node 35 項通過、語法檢查通過。前版 c876d59 CI 與 CodeQL 均成功、未解決警示 0 項。其他容器的無標記截斷及完整一小時真模型推論仍待驗收。

2026-11-28: Reject the first audio stream if PyAV flags a corrupt packet or frame before model construction or SRT creation. A truncated synthetic PCM WAV regression and existing compressed audio, multiple audio track, and one-hour decode boundary tests passed. Windows Python 29 passed / 1 POSIX skip; Node 35 passed; JS syntax and diff checks passed. Silent truncation without decoder corruption flags and full-hour real-model inference remain unverified.

2026-11-28: CodeQL #2, #3, #10: request extensions select server-owned literal filenames in a temporary directory. #4, #5: preview uses validated MIME types and browser-generated blob URLs. #6: malformed subtitle markup cannot retain literal angle brackets. Regression: Node 35 passed; Python 29 passed, 1 POSIX skip; both Chromium synthetic browser suites passed. GitHub reports all six original alerts fixed on 2bc8199. Follow-up #11 flagged the subtitle regex; the revised parser splits and filters delimiters before joining, including removal of literal mathematical angle signs. Node 35 passed and Chromium browser smoke passed for the revised parser; GitHub CI and CodeQL succeeded on da692fb; all 11 historical alerts are fixed.

本機轉錄逾時、取消或清理後若無法確認程序終止，服務會拒絕後續轉錄，保留程序參照並於服務關閉時重試回收；請檢查殘留程序及暫存資料，再重新啟動服務。受控失敗的回歸測試不代表實際 OS 拒絕終止時必能回收。


Linux 本機轉錄在 cgroup v2 已委派且 `cpu`、`memory`、`pids` 控制器及 `cgroup.kill` 可用時，會以 cgroup 管理整個 worker 程序樹，設定 `memory.max`、`pids.max`，並由獨立 watchdog 累計 `cpu.stat`、逾時後清理整組程序。缺少必要委派或控制器時會拒絕啟動。此路徑已在 delegated Ubuntu CI 驗證記憶體、程序數、累計 CPU、`setsid` 後代及宿主退出清理；macOS 正式轉錄入口以 Sandbox 禁止衍生程序、限制 CPU 時間 14400 秒，並由監督程序直接清理 worker；4 GiB 記憶體硬限制未能保證。其餘 POSIX 平台使用獨立程序群組，整組資源硬上限及逃逸防護不具保證。

本機 Whisper 轉錄限制為每次最多 60 分鐘實際解碼音訊（16 kHz mono PCM 樣本累計）、SRT 最多 100000 字元及 400000 bytes；超限停止處理，網頁回傳 HTTP 413 並提示分段轉錄。

這是單機展示原型，不是多帳號家教服務。資料保存在同一瀏覽器來源的 IndexedDB；目前的 `learnerId` / `subjectId` 檢查只用來避免程式誤混資料，**不能阻止同一瀏覽器的其他使用者存取資料**。沒有登入、伺服器授權、資料靜態加密或跨裝置備份。

## 使用限制

本機一鍵影音轉錄服務 `tools/local_server.py` 僅監聽 `127.0.0.1`，限制 Host、來源與隨機工作階段權杖，允許固定路徑提供靜態資源，禁止讀取 repo 文件與隱藏檔案；單次 100 MB、一次只執行一個任務，暫存檔在完成、失敗或取消後清理。這些保護**不構成完整的本機程序隔離**：同一裝置的不可信程序可能存取 loopback，瀏覽器擴充功能及惡意本機軟體亦在威脅模型之外；勿用於多使用者共享主機或敏感教材。模型首次取得權重可能連網，請核對下載來源；轉錄內容不會自動傳給雲端 AI。

上傳連線設有 15 秒閒置逾時及 300 秒上傳總時限，服務關閉時會嘗試取消正在執行的工作並通知子程序結束；這不保證外部模型程序及其衍生程序均已回收，正式使用前仍須在 Windows 真實模型環境驗收。

Windows 工作程序採 Job Object 限制同一批衍生程序的存活期，Job handle 關閉時終止已加入的程序。程序以暫停狀態建立，加入 Job 後才恢復。每組 Job 限制 committed memory 為 4 GiB、同時存活程序數為 8；另保留 1800 秒轉錄逾時。另限制整組累計 user-mode CPU 時間為 14400 秒（非 CPU 使用率限制）；Linux 使用上述 cgroup v2；此機制不能保證處理所有外部程序逃逸或異常關閉情境。

- GitHub 原始碼 Repository 已由使用者於 2026-11-23 主動設為 public；允許將經檢查、未含敏感資料的程式與合成測試推送至 `SanHsien/learnforge`。這不代表授權啟用 GitHub Pages 或公開部署服務。不得提交真實家人資料、教材、作答或憑證；Repository 可見性不是部署後的使用者存取管制。
- 不儲存真實敏感家人資料、身分證件、健康資訊、帳密、API key；開發與測試使用虛構資料。
- JSON 匯出檔包含教材與學習紀錄，應在自己的受保護裝置保存；清除網站資料將可能失去原資料。
- 複製 AI 家教提示詞後，資料可能傳給所使用的第三方 AI；選用直接 API 預設關閉，須逐次預覽並同意才傳送目前提示詞到固定 HTTPS 供應商。憑證僅在本機服務程序環境使用，禁止重導向與代理。先前問答僅暫存於頁面記憶體，預設不納入新請求；每次額外選取及完整預覽後方可傳送，切換學習範圍、平台或資料選項時清除。第三方可能保留資料，送出後無法撤回；送出前自行檢視並去識別。

## 未來正式版的必要控管

使用者登入、後端逐請求授權與資料庫列級隔離、資料最小化、傳輸加密、備份加密、刪除與匯出權限、可稽核的家長/監護人管理。這些尚未實作，不可因 UI 選單隔開就視為完成。

## 漏洞回報

以私人途徑聯絡 repo 擁有者；避免在公開 issue 發布資料、權杖或可利用細節。修補時加入能重現漏洞的合成資料測試。


Windows 宿主強制終止時，獨立清理程序會嘗試移除該工作專屬暫存目錄，並在有限時間內重試。部分上傳及活動合成轉錄程序的 HTTP 測試已有清理證據；此機制無法保證斷電、清理程序自身被終止或 OS 拒絕刪除時清除資料。

Linux 正式啟動入口另使用使用者狀態目錄下的私有開機分區，依核心 boot ID 區別開機期間；接收教材前同步持久化工作目錄識別標記。後續開機啟動時只嘗試清除具相符標記的舊開機目錄，保留目前開機及無法識別的資料。Linux CI 已通過模擬 boot ID 切換驗收；清理時保留所有權標記至教材內容移除並同步目錄後；受控清理中斷復原已通過 Linux CI，實際斷電仍待驗收，亦不提供磁碟資料安全抹除或同 UID 惡意程序防護。
