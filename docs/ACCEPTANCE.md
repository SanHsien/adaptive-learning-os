# 驗收清冊

2026-12-02：Windows 實機使用 Playwright Firefox 159.0 與 WebKit 27.2，透過正式 recognizeImage() 辨識 2200×2200 合成圖片，在 Tesseract recognize() 已開始且 Promise 尚未完成時呼叫 browser.close()。以啟動 Playwright 後的程序快照為基準，保留新出現後代程序的 Windows handle，Firefox 與 WebKit 各 7 個仍存活的取樣程序均退出，關閉及確認退出分別耗時 1.201 與 0.316 秒，測試 exit 0（chunks 73b61b、0ccba9）。此為單次正常關閉、取樣後代及合成資料證據，尚未涵蓋強制終止、其他 OS 或長期穩定性。P0 仍未完成。

2026-11-30：同一 Windows Job Object 4 GiB 限制下，30 秒合成音訊 Large-v2 CUDA 批次獨立 VAD 診斷，INT8（chunk 63acd7）及僅診斷程序覆寫為 INT8_FLOAT16（chunk 36fc6d）均於模型初始化發生 mkl_malloc 配置失敗，exit 1。QueryInformationJobObject 回報 PeakJobMemoryUsed 分別 4387254272 與 4384014336 bytes，JobMemoryLimit 均為 4294967296 bytes。此支持資源限制相關假設，但未單獨證明配置失敗的直接原因；切換精度未改善，未放寬限制。458876b 的 CI 46444977229 與 CodeQL 46444977216 均成功。

2026-11-30：Windows RTX 3060 Large-v2 CUDA INT8 批次獨立 VAD 的 3600 秒合成 M4A 資源驗收失敗（exit 1，chunk 42c1df）。正式 worker 在 CTranslate2 Whisper 模型初始化時出現 RuntimeError: mkl_malloc: failed to allocate memory，未進入轉錄。Windows Job Object 設定 4 GiB 記憶體限制，尚未確認與本次失敗的因果關係；未放寬限制或變更正式模型設定。品質矩陣的 INT8_FLOAT16 直接診斷不等同正式 worker 資源驗收。d7b3e18 的 CI run 46443162079 與 CodeQL run 46443162086 均成功。P0 仍待自然人聲、跨硬體及資源驗收。

2026-11-29：重新執行 Chrome OCR 執行中關閉驗收（`.venv/Scripts/python.exe -u tools/browser_ocr_close_smoke.py`，exit 0）。Chrome 158.0.8127.37 在確認 1 個 OCR Worker target 存活時呼叫 `browser.close()`，關閉耗時 0.458 秒，7 個 Chrome 作業系統程序 PID 全數退出。此為合成圖片及單次關閉驗收，僅證明本機此版本 Chrome 的程序樹退出；不代表頁面端 `finally` 回呼可在瀏覽器終止後執行，也不代表其他瀏覽器或 OS 行為。P0 仍未完成。

2026-11-29：在上述驗收紀錄更新後重新執行本機回歸，`npm ci` 安裝 42 套件且 audit 0 vulnerabilities；`npm test` 36/36；Python unittest discovery 71 項、65 通過及 6 項平台專用略過；相依 freshness 19/19；`src/`、`tests/` 共 10 個 JavaScript 檔案 `node --check` 全數通過；`git diff --check` 通過。Windows 的 5 項 Linux cgroup v2 專項測試均依平台條件略過，Linux 實機證據仍以 Ubuntu delegated CI run `46247493934` 為準。npm 顯示 Tesseract.js postinstall 尚未列入 allowScripts，未變更安裝腳本允許清單。

2026-11-29：重新執行獨立六句 held-out 合成教材矩陣，RTX 3060 CUDA INT8_FLOAT16、Medium、三個獨立 zh-TW WinRT 聲線，標準詞級時間戳及批次模式共六組（`.venv/Scripts/python.exe -u tools/real_whisper_quality_matrix.py --model medium --device cuda --compute-type int8_float16 --standard-word-timestamps --winrt-voices --heldout`，exit 0）。Quality gates 6/6、Equivalent quality gates 6/6；CER 0–1.37%，算式與四項術語均命中。Yating 批次模式 CER 1.37%、對齊及涵蓋 5/6，其餘五組 CER 0、對齊及涵蓋 6/6。此為同一 RTX 3060 主機上的合成 WinRT 聲線泛化測試，不能替代原始教學教材、自然人聲或跨硬體驗收。P0 仍未完成。

2026-11-29：以獨立六句 held-out 合成教材及三個獨立 zh-TW WinRT 聲線，驗證 Large-v3 CUDA INT8_FLOAT16、標準模式啟用詞級時間戳與批次模式（session 4333，`tools/real_whisper_quality_matrix.py --model large-v3 --device cuda --compute-type int8_float16 --standard-word-timestamps --winrt-voices --heldout`，exit 1）。標準模式 2/3 通過，批次模式 3/3 通過，兩模式合計 5/6；等價品質門檻亦為 5/6。三聲線均正確辨識四項獨立術語及算式，CER 0–1.37%；Hanhan 標準模式有一處蒸發句錯辨「液態」為「一態」，且時間對齊僅 3/6，其他兩聲線標準模式及三聲線批次模式均達對齊門檻。此結果支持批次模式在該組合成 held-out 測試的品質與時間對齊表現，但仍非自然人聲或真實教材驗收，不能據此改變正式預設。首次啟動因程序 PATH 未包含 NVIDIA CUDA DLL 而失敗，依既有方式只在該 PowerShell 程序補入虛擬環境 NVIDIA bin 路徑後完成；未修改系統 PATH。

2026-11-29：Linux delegated cgroup v2 整合驗收，GitHub Actions run `46247493934`、commit `85b074d226dc72386cc1d0bbe73673b7247c1a16`、job `141297831831` 成功。Ubuntu runner 在 delegated systemd scope 啟用 `cpu`、`memory`、`pids` 控制器，Python unittest discovery 執行 71 項，其中 61 項通過、10 項平台專用測試略過；五項 Linux cgroup 整合測試全數通過，分別驗證核心 `memory.max`、`pids.max`、累計 `cpu.stat` watchdog、`setsid` 後代仍受 cgroup 管理並可清理，以及宿主退出後獨立 watchdog 清理後代。CI step 成功結束亦確認 `work-cgroup-ci.sh` 的 `EXIT` trap 完成控制器停用、runner shell 移回委派父層，以及 runner／測試 cgroup 目錄移除。CodeQL run `46247493985` 的 Python 與 JavaScript/TypeScript 掃描均成功，當次 GitHub open code-scanning alerts 查詢為 0。此證據僅適用於該 delegated Ubuntu CI 環境，尚未證明其他 Linux 委派配置或其他 POSIX 平台；Windows 本機環境不提供 Linux cgroup v2。P0 仍未完成。

2026-11-29：新增 `tools/browser_ocr_close_smoke.py`，使用 Chrome 158.0.8127.37 與合成圖片，在真實 Tesseract `recognize()` 已進入且 CDP 確認仍有 OCR Worker target 時直接呼叫 `browser.close()`。首次驗收關閉耗時 0.382 秒；本輪重新執行仍確認 1 個 OCR Worker target 存活，關閉耗時 3.558 秒，Chrome 回報的 7 個作業系統程序 PID 均已退出，專項 exit 0。此證據確認使用者關閉瀏覽器時 Chrome 程序樹退出；瀏覽器程序結束後無法再觀察頁面端 `finally` 回呼，亦不代表其他瀏覽器版本或 OS 行為。P0 仍未完成。

2026-11-29：重新驗收目前 main（85b074d226dc72386cc1d0bbe73673b7247c1a16）。`npm ci` 安裝 42 套件、audit 0；`npm test` 36/36；Python 工具執行 71 項、65 通過及 6 略過；相依 freshness 19/19；`src/`、`tests/` JavaScript 語法檢查及 `git diff --check` 通過。安裝 Playwright 1.65.2 與 Pillow 13.0.0 至專案 `.venv` 後，`tools/browser_smoke.py` 使用 Chrome 158.0.8127.37 完成合成資料匯入、OCR、取消、學習者隔離、匯出／匯入，程序 exit 0，`browser.close()` 正常返回。此結果證實 E2E 結束後 Chrome 可正常關閉，尚未驗證 OCR 執行中使用者關閉 Chrome 的行為。Windows 執行環境未提供 Linux cgroup v2，六項略過包含 POSIX 專用測試；Linux delegated cgroup v2 仍以 GitHub Actions run 46247493934（commit 85b074d，job 141297831831，success）為實機證據。P0 未完成。

2026-11-29：補做 Firefox 1572 實機瀏覽器 E2E（Playwright Firefox，完整 `tools/browser_smoke.py`，exit 0）。SRT/VTT、PDF、DOCX、掃描 PDF、混合 PDF、圖片 OCR、跨科及跨學習者取消、資料隔離、匯出／匯入均通過，無外部請求。取消測試追蹤到每輪 2 個 Tesseract Worker，其中 1 個已進入 `recognize()`、另 1 個在初始化後尚未辨識；兩者均各終止一次，兩輪共 4 個 Worker 全數完成終止，無錯誤。原先「一次取消必須剛好呼叫一次 terminate」的測試假設不符合掃描 PDF 多 Worker 實際生命週期，已改為逐 Worker 驗證恰好終止一次，保留至少一個活躍辨識 Worker 的取消驗收。另修正瀏覽器 smoke 的非同步學習空間切換等待條件，避免舊 workspace 標題或教材值造成競態誤判。Chrome 158.0.8127.37 同版完整 E2E 亦通過；OCR 執行中直接關閉瀏覽器，CDP 回報的 7 個 Chrome OS PID 均於 0.413 秒內確認退出（exit 0）。以上為 Windows 單機 Firefox／Chrome 實機證據，未涵蓋 WebKit、其他 OS 或其他硬體。P0 未完成。

2026-11-29：服務關閉時保留未確認終止的活動程序並輸出警告；活動 HTTP handler 仍負責 communicate，避免兩處同時讀取管線。新增受控失敗回歸，確認取消旗標、程序參照保留及活動工作結束後的回收。完整本機 npm ci、Node 36/36、JS 語法、Python 工具 43 通過／1 POSIX 跳過、freshness 19/19、diff 檢查均 exit 0（ee4c13、f2714e）。實際 OS 終止失敗及宿主異常退出仍待驗收。

2026-11-29：轉錄工作清理失敗時保留 Job handle／程序群組及程序參照，封鎖後續請求（503），服務關閉時重試終止與回收。受控 PermissionError 測試使用真正睡眠子程序，首次關閉保留仍存活的程序，第二次關閉確認根程序退出；另覆蓋群組識別保留及 HTTP 500→503。Windows 早期拒絕上傳偶發 WinError 10053，新增有限 socket drain（64 KiB、約 0.2 秒），後續兩輪 Python 工具測試各 42 通過、1 POSIX 跳過；freshness 19/19，Node 36/36，JS 語法及 diff 檢查通過（前輪執行證據 86830c、a67944、c1b455）。本輪 npm ci exit 0（5a534a 後續輸出）。錯誤注入不代表實際 OS 拒絕終止；暫存清理、宿主異常退出、程序群組逃逸及 POSIX 資源上限仍待驗收。有限 drain 不保證消除所有連線重設。

2026-11-28：新增 MP3 首個 MPEG Layer III 音框 Xing/Info 宣告位元組數檢查及 ID3 長度檢查。合成 MP3 含 ID3 與無 ID3 的正常檔均可解碼，完整封包邊界截斷於模型建立前拒絕且無 SRT；無 Xing/Info 的正常檔仍可解碼。無宣告總長度或宣告不準確的 MP3 仍可能漏判，未宣稱完整性保證。Node 35 項通過、npm ci 與語法檢查通過；Python 轉錄 15 項通過，HTTP 套件首次全跑有 WinError 10053，獨立重跑 19 項通過、1 項 POSIX 跳過。

2026-11-28：新增 WebM EBML 頂層元素宣告長度檢查，保留合法未知長度 Segment。實測 PyAV 16.1.0 合成 Opus WebM 截半原可回傳 16536 樣本，修正後於模型建立前拒絕且無 SRT。正常 WebM 解碼及未知長度標頭測試通過。MP3 截半原可回傳 15760 樣本，尚待處理；未知長度 Segment 的內部截斷仍可能無法辨識。Python 33 項通過、1 項 POSIX 跳過，Node 35 項通過，npm ci、語法及 diff 檢查通過。前版 69e51bd CI/CodeQL 成功，未解決警示 0 項。

2026-11-28：新增 MP4/M4A ISO BMFF 頂層區塊長度檢查，支援 32-bit、64-bit 延伸及合法延伸至 EOF 的區塊。合成 faststart AAC 於完整封包邊界截斷時，拒絕於模型建立前且不產生 SRT；正常檔案可解碼。Windows Python 31 項通過、1 項 POSIX 跳過，Node 35 項通過，npm ci、語法及 diff 檢查通過。前版 6546794 CI/CodeQL 成功且未解決警示 0 項（前輪查證）。頂層長度一致或 EOF 區塊仍可能存在無法偵測的截斷；MP3/WebM 與完整一小時真模型推論待驗收。

2026-11-28：新增 RIFF/WAVE 宣告長度檢查。合成 PCM WAV 在完整封包邊界截斷時，PyAV 19.0.2 原先無損毀標記且仍回傳部分音訊；修正後於模型建立前拒絕，未產生 SRT。Windows PyAV 16.1.0（與 CI 固定版本相同）Python 29 項通過、1 項 POSIX 跳過；Node 35 項通過、語法檢查通過。前版 c876d59 CI 與 CodeQL 均成功、未解決警示 0 項。其他容器的無標記截斷及完整一小時真模型推論仍待驗收。

2026-11-28: Reject the first audio stream if PyAV flags a corrupt packet or frame before model construction or SRT creation. A truncated synthetic PCM WAV regression and existing compressed audio, multiple audio track, and one-hour decode boundary tests passed. Windows Python 29 passed / 1 POSIX skip; Node 35 passed; JS syntax and diff checks passed. Silent truncation without decoder corruption flags and full-hour real-model inference remain unverified.

2026-11-28: CodeQL #2, #3, #10: request extensions select server-owned literal filenames in a temporary directory. #4, #5: preview uses validated MIME types and browser-generated blob URLs. #6: malformed subtitle markup cannot retain literal angle brackets. Regression: Node 35 passed; Python 29 passed, 1 POSIX skip; both Chromium synthetic browser suites passed. GitHub reports all six original alerts fixed on 2bc8199. Follow-up #11 flagged the subtitle regex; the revised parser splits and filters delimiters before joining, including removal of literal mathematical angle signs. Node 35 passed and Chromium browser smoke passed for the revised parser; GitHub CI and CodeQL succeeded on da692fb; all 11 historical alerts are fixed.

2026-11-28：新增真實 OS 子程序的 HTTP 逾時回歸，以測試替換首次 communicate 等待為 0.1 秒，保留正式終止及回收路徑。驗證 HTTP 504、程序退出、暫存目錄移除、工作槽釋放及下一請求可進入驗證流程；Windows Python 28 項通過、1 項 POSIX 跳過。此為合成睡眠程序，未驗證真 Whisper 逾時或實際終止失敗情境。


2026-11-27：本機轉錄達 1800 秒逾時後，終止程序並最多再等待 10 秒回收；若終止或回收失敗，HTTP 504 回報狀態未確認，該服務拒絕後續轉錄（HTTP 503），須檢查殘留程序後重新啟動。Windows Python 27 項通過、1 項 POSIX 跳過，含模擬二次逾時及拒絕新工作測試。實際終止失敗時的殘留程序及暫存清理仍未驗收。


2026-11-27：Linux CI 改以獨立 Python venv 安裝固定版本 PyAV 16.1.0 與 NumPy 2.5.5，並先確認可匯入，避免實際影音解碼案例因缺少依賴而跳過。版本沿用 Windows 已驗收環境；僅接受 wheel，不下載 Whisper 模型。Windows Python 26 項通過、1 項 POSIX 跳過，Node 33 項通過，安裝、語法、編譯及 diff 檢查通過。前版 c0c3e50 CI 與 CodeQL 成功；新版 Linux wheel 相容性及 CI 結果待確認。


2026-11-27：新增實際 60 分鐘解碼邊界回歸，以 16 kHz mono ALAC/M4A 合成靜音、檔案均低於 100 MiB；3600 秒精確取得 57600000 樣本，3601 秒遭拒。Windows Python 26 項通過、1 項 POSIX 跳過，Node 33 項通過，安裝、語法、編譯與 diff 檢查通過。前版 5feb04a CI 與 CodeQL 均成功。此為解碼驗收，完整一小時真 Whisper 推論、跨硬體效能及 POSIX 整組資源限制仍待驗收。


2026-11-27：以實際 PyAV 編解碼合成 MP4（MPEG-4/AAC）及 WebM（VP8/Opus），每檔含 20 個視訊畫面與兩條不同音軌，確認只解碼第一音軌及超限拒絕。無音軌 MP4、損壞容器及模擬解碼超限均未建立 SRT，亦未建立 Whisper 模型。Windows Python 25 項通過、1 項 POSIX 跳過，Node 33 項通過，安裝、語法、編譯與 diff 檢查通過。前版 f6d1d23 CI 與 CodeQL 均成功。完整 60 分鐘、截斷容器、真模型視訊推論及跨硬體仍待驗收。


2026-11-27：新增 MP3、M4A、MP4（AAC 音軌）與 WebM（Opus 音軌）實際 PyAV 編解碼回歸測試，使用 48 kHz 合成音訊驗證重取樣至 16 kHz、3 秒限額接受及 1 秒限額拒絕。Windows Python 23 項通過、1 項 POSIX 跳過，Node 33 項通過，語法與 diff 檢查通過。前版 bf7ee0a 的 Linux CI 與 CodeQL 已成功。短音訊測試尚未涵蓋完整 60 分鐘、視訊畫面、多音軌及跨硬體長期負載。

2026-11-26：POSIX 轉錄工作使用獨立 session/process group，取消、逾時、正常結束時以 SIGKILL 清理仍在群組內的程序；避免繼承 stderr pipe 阻塞根程序回收。新增根程序先退出後以檔案鎖驗證子程序清理的 POSIX 回歸測試。Windows Python 22 項通過、1 項 POSIX 跳過，Node 33 項通過，語法與 diff 檢查通過。Linux CI 尚待驗證；群組逃逸、宿主異常退出及 POSIX 整組 CPU／記憶體限制仍未涵蓋。

2026-11-26：Windows Job Object 新增整組累積 user-mode CPU 時間上限 14400 秒（初始政策），保留獨立 1800 秒 wall-clock 逾時、4 GiB committed memory 與 8 個同時程序上限。1 秒低限額測試確認 CPU-bound worker 非零退出；Python 22/22、Node 33/33、語法及 diff 檢查通過。30 秒合成中文真 Whisper small smoke PASS，退出碼 0，耗時 97.53 秒、取樣程序樹 CPU 201.64 秒、Working Set 峰值 1032.8 MiB、最多 2 程序、313 次取樣。取樣 CPU 含 kernel 與 user 時間，與 Job user-mode 預算不同；低限額測試尚未驗證多子程序累加，非 Windows 等效限制、長影音與跨硬體驗收仍待完成，P0 持續進行中。

2026-11-26：本機轉錄改以 PyAV 逐音訊 frame 重取樣為 16 kHz mono，累計實際 PCM 樣本限制 60 分鐘；SRT 逐段累計限制 100000 字元及 400000 bytes，超限 CLI exit 75、HTTP 413，拒絕輸出並清理暫存及任務槽。以實際合成 WAV 兩秒及一秒測試界線，SRT 生成器超限停止消費後續段落，HTTP 超限清理測試通過。Windows .venv Python 21/21、Node 33/33、語法與 diff 檢查通過；30 秒合成中文真 Whisper small smoke PASS，exit 0，40.27 秒，取樣 Working Set 1032.6 MiB。Windows Job 低程序限額測試改用 base interpreter，避免 venv launcher 本身佔用第二程序而提前失敗。60 分鐘為初始政策，未實測完整 60 分鐘或所有壓縮格式的極限；CPU 累積時間、非 Windows 等效程序資源限制及長期驗收仍待處理。

2026-11-26：Windows 轉錄 Job Object 新增 4 GiB 整組 committed memory 與 8 個同時存活程序上限；保留 1800 秒 wall-clock 轉錄逾時。低限額負向測試確認 128 MiB Job 拒絕 256 MiB 配置、1 程序 Job 拒絕建立子程序，後續 worker 正常退出。Python 18/18、Node 33/33 通過。改由正式 launch_worker 啟動的 45 秒合成中文 Whisper small smoke PASS（exit 0），耗時 121.22 秒、取樣 Working Set 1036.1 MiB、累積 CPU 206.03 秒、最多 2 程序、383 次取樣。Working Set 與 committed memory 為不同指標；尚未設定 CPU 時間硬上限、解碼長度上限或非 Windows 等效限制，P0 持續進行中。

## 本機自動化

2026-11-25：Windows 真 Whisper small CPU int8 資源 smoke（--duration-seconds 180）使用約 180 秒合成中文語音，PASS、退出碼 0；轉錄耗時 74.69 秒，程序樹取樣 Working Set 峰值 1039.3 MiB、累積 CPU 250.50 秒、最多 2 程序、259 次取樣。此為單次本機量測，尚未證實硬性資源上限或跨環境長期穩定性，P0 持續進行中。

2026-11-25：真 Whisper small 45 秒合成中文音訊首段解碼後，新增 --action crash（強制終止 worker）及 --action shutdown（關閉 localhost 服務）驗收，各一輪均 PASS，整批退出碼 0。異常退出 HTTP 500、首段 54.08 秒、取樣 Working Set 峰值 1027.9 MiB、清理 0.06 秒；服務關閉 HTTP 409、首段 53.32 秒、峰值 1025.2 MiB、清理 0.22 秒。兩者均確認 worker 退出、暫存刪除及工作槽釋放。此為受控故障注入與正常服務關閉，不代表宿主突然斷電或所有異常皆可清理；長影音資源限制仍待驗收，P0 持續進行中。

2026-11-25：修正真 Whisper 取消 smoke 的 HTTP 等待設定，POST 採首段等待上限加 60 秒，DELETE 採獨立 30 秒上限，避免固定 180 秒提前中斷較長的首段等待。Python 17/17、Node 33/33、語法及差異檢查通過；尚未實測超過 180 秒的首段等待，P0 持續進行中。

2026-11-25：Windows 執行 `python -u tools/real_whisper_inference_cancel_smoke.py --cycles 3 --duration-seconds 45 --first-segment-timeout 150`（專案 `.venv`），退出碼 0、三輪均 PASS。首段耗時 44.18／34.84／31.62 秒；程序樹 Working Set 取樣峰值 1027.9／1027.6／1031.3 MiB；累積 CPU 152.17／130.56／118.86 秒；最大程序數均為 2；取樣 316／253／230 次（取消前 315／252／230 次）；取消至清理 0.06／0.08／0.06 秒。每輪 HTTP DELETE 200、POST 409、子程序退出、暫存移除與工作槽釋放均通過。未重現先前逾時，但原因仍不明；約 0.1 秒取樣及三輪短期測試不能證明硬性資源上限或長期穩定性。

2026-11-25：新版 Job Object 啟動路徑額外執行 `.\.venv\Scripts\python.exe -u tools/real_whisper_inference_cancel_smoke.py --cycles 1 --duration-seconds 45 --first-segment-timeout 150`，退出碼 0。首次解碼 77.25 秒，程序樹取樣 Working Set 峰值 1033.8 MiB，程序樹累積 CPU 179.53 秒，取消至清理 0.07 秒，子程序退出、暫存移除通過。單次成功仍不足以解釋先前 100 秒逾時的全部原因。

2026-11-25：Windows `.\.venv\Scripts\python.exe -u tools/real_whisper_inference_cancel_smoke.py --cycles 1 --duration-seconds 20 --first-segment-timeout 100` 退出碼 0。修改前首次片段約 21.24 秒、程序樹取樣 Working Set 峰值 602.2 MiB；Windows worker 改採暫停建立、Job 指派後恢復執行後，再測首次片段 18.47 秒、Working Set 取樣峰值 651.3 MiB、取消至清理約 0.07 秒、子程序退出及暫存清除均通過。Python 17/17、Node 33/33 通過。45 秒合成音訊曾在 100 秒內未觀測到首段，仍需調查；跨 Windows 版本與持續負載尚未驗收。

2026-11-24：針對 GitHub Linux CI `dabccb5` 的工作槽釋放時間競爭，`tools/test_local_server.py` 在每次測試開始與連續取消後，最多等待 5 秒確認 `server.active` 已釋放，逾時仍判定失敗。這保留清理缺陷偵測，並避免將 HTTP 先回覆造成的短暫狀態誤報為資源洩漏。最終 CI 結果以新提交為準。

2026-11-24：Windows `.venv` 真實 faster-whisper small 合成語音，`python -u tools/real_whisper_inference_cancel_smoke.py --cycles 3` 三輪均 PASS，程序退出碼 0。首次解碼後至取消期間，三輪各取樣 5／5／6 次，程序樹 Working Set 峰值 589.0／582.4／589.8 MiB、程序樹累積 CPU 187.28／169.84／184.78 秒、最大程序數均 2；每輪 HTTP 取消與 POST 回覆、工作槽、子程序退出和暫存清理皆通過。CPU 是程序已累積的計數，取樣僅涵蓋首次解碼之後，不能推論完整執行期間記憶體峰值或長期穩定性。本機 Node 33/33、Python 16/16 通過。GitHub `bc57f58` CI、CodeQL 均成功，前版 `c04123a` CI 失敗的兩項 Linux 測試待追蹤偶發性。

2026-11-23：新增 OCR 連續兩次在辨識已開始後取消、第三次重新辨識成功的合成 Worker 測試，逐 Worker 檢查 `terminate()` 呼叫次數。這是 Node 模擬測試，不代表已量測瀏覽器內真實 Tesseract Worker 的取消時間或資源使用量。

瀏覽器測試新增對真實 Tesseract `createWorker`、`recognize`、`terminate` 的非替代式計數包裝；測試須在 `recognize()` 確實啟動後才切換科目或學習者，確認舊教材未跨 scope 出現且 Worker 各終止一次。此計數不等於 Worker 終止耗時測量。

2026-11-23：進一步觀測真實 `worker.terminate()` Promise 的完成與 `performance.now()` 毫秒耗時；跨科目、跨學習者兩次取消各檢查呼叫與完成數相同、沒有終止錯誤，且單次小於 15 秒。這是瀏覽器內終止方法的耗時，不等於 OS 層級記憶體已全數回收。

本次 Chromium 149 瀏覽器實測兩次終止耗時分別約 0.1 ms、0.2 ms，測試退出碼 0；此數值僅反映包裝的 Promise 完成時間，不能推論實際 OCR 資源回收速度或長時間穩定性。

2026-11-23：Chromium Headless Shell 149.0.7827.55 執行 `python -u tools/browser_smoke.py`，跨科及跨學習者兩輪取消均在真實 `recognize()` 進入後進行，均確認舊內容不越界且 `terminate()` 各一次；瀏覽器正常關閉、Python 退出碼 0。`npm ci`、`npm test`（31/31）、JS/Python 語法檢查與 `git diff --check` 通過。尚未量測實際資源釋放耗時與長時間反覆操作。

執行 `npm ci`、`npm test` 及 `node --check` 檢查 `src/`、`tests/` 內 JavaScript。必測性質：不同 learner/subject 的教材與作答不可混查、不可跨 scope 修改、匯入建立新副本、無效備份拒絕、家教提示限單一 scope。

## 真實瀏覽器：已完成合成資料基本驗收（2026-11-22）

執行 `python tools/browser_smoke.py`，Playwright + Google Chrome Chromium 157.0.8103.80，結果 `PASS`，退出碼 0。覆蓋新增甲乙學習者、各科教材與作答、切換 UI、單科 JSON 匯出、隔離式匯入、重新整理保留、全新瀏覽器 context 無原資料。此結果僅證明基本功能流程，不代表帳號安全隔離、真實資料或所有瀏覽器可用。

在 localhost 啟動靜態伺服器，以乾淨的瀏覽器 profile 手動或自動執行：

1. 建立甲/乙兩位學習者，各建數學，甲另建英文；存入彼此不同的無敏感文字教材。
2. 每個 scope 各存一筆不同作答；切換後只顯示該 scope 的內容與正確複習日期。
3. 匯出甲數學，不包含甲英文、乙數學；匯入後新增獨立家人與科目，原資料不變。
4. 重新整理頁面後資料保留，使用全新瀏覽器 profile 則看不到舊 profile 的資料。
5. 只用合成資料；記錄測試日期、瀏覽器版本與結果。其他瀏覽器、人工可用性與各檔案格式匯入仍待驗證。

## 資料完整性回歸（2026-11-22）

`npm test` 共 13 項通過：拒絕偽造 learner/subject/scope/id 欄位、拒絕空白作答及超長教材、拒絕畸形匯入並確認沒有新增部分學習空間；另覆蓋同科並行儲存版本遞增與跨 scope 拒絕。Playwright 合成資料瀏覽器測試已覆蓋 Markdown 匯入預覽、確認儲存、匯出與隔離式匯入。PDF、Word、圖片及影音解析仍屬 ROADMAP P0 待辦。

## PDF 與 DOCX 匯入（2026-11-22）

已實作本機 PDF 與 DOCX 擷取器。PDF.js 關閉 eval、逐頁擷取並限制 100 頁；無文字層頁面可執行本機 OCR（最多 20 頁）。檔案限制 8 MB，內容限制十萬字元。擷取失敗不得寫入既有教材，預覽後仍需手動儲存。

2026-11-22：Chrome 157.0.8103.80 執行 `python -u tools/browser_smoke.py` 結果 PASS。使用程式生成的 PDF／DOCX 測試選檔、文字預覽、確認儲存與來源顯示；損壞 PDF／DOCX 測試確認解析錯誤不覆蓋已儲存教材。掃描 PDF 單頁合成測試見下方；尚未涵蓋真實世界複雜文件與所有格式邊界。

## 圖片教材預覽與人工輸入（2026-11-22）

PNG、JPEG、WebP 須驗證副檔名、檔頭及 8 MB 上限；圖片僅用本機 blob URL 暫時預覽，不保存原圖。可執行本機 OCR，也可人工輸入；確認後才可儲存並記錄圖片來源；切換學習空間即清除預覽。2026-11-22：Chrome 157 合成圖片端到端測試 PASS（選檔、預覽、OCR、人工修正、儲存、來源顯示與清除預覽）。真實圖片與所有格式邊界仍待驗證。

## 本機繁體中文 OCR 與掃描 PDF（2026-11-22）

OCR 接入 `AbortSignal`，切換家人／科目或改選檔案時中止舊辨識並清理 Worker。`tests/ocr.test.js` 以合成 Worker 確認取消後不交付結果且只清理一次，並驗證初始化期間取消後仍可清理 Worker；PDF 渲染可取消。2026-11-22：27 項 Node 測試通過，Chrome 157 合成資料 E2E 通過；大型真實掃描的中止速度仍須壓力測試。

新增文字檔讀取及 DOCX 解碼完成前取消的負向測試；掃描 PDF 頁面轉為 PNG 後再次檢查取消，PDF 文字層擷取後也會檢查取消。仍未證實長檔與混合型 PDF 在真實瀏覽器中的中斷性能。

後續增補 `tools/browser_smoke.py` 合成三頁 PDF（文字層→影像掃描→文字層），驗證頁碼、順序、掃描頁非空文字及人工確認保存來源 `mixed.pdf`。曾以八頁掃描 PDF 測試匯入時切換至另一科；UI 檢查雖未出現跨科覆蓋，Chrome `browser.close()` 階段卻持續阻塞，整體無法視為驗收成功。長檔取消須另行定位資源清理問題並復測，不能僅憑 UI 顯示 PASS 判定完成。

2026-11-22 追加：`src/ocr.js` 清理改為共用同一個終止 Promise，測試以延後完成的 `terminate()` 驗證取消後不會提早返回。`npm ci` 成功、`npm test` 30/30 通過、JavaScript `node --check` 與 `git diff --check` 通過。執行 `python -u tools/browser_smoke.py` 時混合型 PDF 與隔離／匯入操作均輸出 PASS，但執行程序未自行退出，最終以 Ctrl-C 中斷（exit 1）；**完整 Chrome E2E 仍未通過**。已新增 browser 關閉前後階段記錄，下一輪應以獨立程序對照無 OCR／圖片 OCR／掃描 PDF／混合 PDF 的退出行為。

獨立最小基準再現：使用 Playwright 同步 API 啟動 Chrome，僅呼叫 `new_context()`、`context.close()` 與 `browser.close()`，不載入專案、不執行 OCR/PDF，輸出 `start`、`launched`、`closing` 後仍卡住，需中斷。另一個基準在 `page.goto('about:blank')` 發生 30 秒 timeout。這些結果顯示本機 Playwright／Chrome 環境自身也有問題，不能將瀏覽器阻塞直接歸咎於 OCR Worker；後續應先檢查瀏覽器版本與 Playwright 相容性及乾淨瀏覽器程序的退出情況。

2026-11-23：使用 Python Playwright 1.65.2 與本機已安裝的 Chromium Headless Shell 149.0.7827.55，指定環境變數 `PLAYWRIGHT_CHROMIUM_EXECUTABLE` 指向其 `chrome-headless-shell.exe` 後，完整 `python -u tools/browser_smoke.py` 退出碼為 **0**，含圖片 OCR、掃描與混合 PDF、八頁掃描 PDF 選檔後切換科目的合成驗收。該取消案例檢查新科目始終空白、切回數學原教材及來源仍存在；不代表已量測長時間運作中的 Worker 實際終止延遲。無須修改生產 OCR 演算法來規避系統 Chrome 的阻塞。預設仍使用系統 Chrome；可透過此環境變數選擇獨立瀏覽器作診斷，且需自行確認執行檔來源與版本。Playwright 預設預期的 Chromium 1255 尚未安裝，故該版本尚未驗證。

Chrome 157 曾執行 `python -u tools/browser_smoke.py` 退出碼 0：利用合成圖片執行繁體中文 OCR，確認非空辨識結果、人工校正後保存圖片來源；另以 Pillow 生成單頁**沒有文字層**的掃描 PDF，經 PDF.js 渲染 + Tesseract.js 辨識，確認逐頁文字預覽、人工儲存及來源保留。混合頁測試新增後亦曾完整退出碼 0，但後續重跑觀察到偶發瀏覽器關閉阻塞，需獨立調查。OCR 必須使用 `vendor/ocr` 的 Worker、WASM 與 `chi_tra.traineddata.gz`，不依賴外部辨識服務。限制：OCR 結果須人工校對；仍未涵蓋複雜掃描、批次大型 PDF、長時間 OCR 真正中止與跨 scope 非同步操作的完整壓力驗收。舊備份允許引用已遺失全文的歷史版本，但不會憑空重建其內容。

## 正式家庭使用：阻擋條件

## 影音暫時播放與人工逐字稿（2026-11-22）

MP3/WAV/M4A/MP4/WebM 限制 100 MB 並驗證檔案簽章，播放以本機 blob URL 進行；未填逐字稿不得將影音來源存成已解析教材，切換 scope 清除暫存媒體。`npm test` 涵蓋格式與拒絕案例；自動語音轉錄尚未提供。瀏覽器端影音播放及切換流程須另行驗證。

## 教材版本模型（2026-11-22）

IndexedDB v2 新增 `materials` store，版本寫入同一交易；版本完整內容、來源、SHA-256、確認狀態及時間戳記可由同科查閱，作答保留教材版本。JSON 備份包含版本歷程並可相容舊 v1 備份。`npm test` 包含版本歷程、跨學習者拒絕、備份還原及舊格式相容測試。舊資料歷史上被覆寫的內容無法恢復。

`tests/migration.test.js` 直接建立 v1 IndexedDB，測試升級後原本的科目、舊作答與版本 3 均保留，首次儲存新版後版本歷程為 3、4；跨學習者讀取仍遭拒。影音人工輸入逐字稿時應繼續保留原始影音來源，不可因文字輸入事件清除來源標記。

必須完成身份驗證、後端逐請求授權、負向跨帳號測試、備份/刪除機制，以及隱私和第三方 AI 資料傳送檢視，才能宣稱具備家人間的安全隔離。

# 影音本機轉錄增量驗收（2026-11-23）

2026-11-24：`python -u tools/real_whisper_resource_smoke.py --duration-seconds 90` 於 Windows 真實 Whisper small CPU int8 以 SAPI 本機合成約 90 秒中文 WAV 測試；完整 Python 退出碼 0，輸出 `PASS`，wall 94.6 秒、取樣程序樹 CPU 212.56 秒、峰值 Working Set 1029.1 MiB、最多 2 程序、324 次取樣。工具提供 30 至 180 秒可選長度。取樣與測試期間限定於單一機器，仍須驗收跨硬體、長期穩定性與資源上限。

2026-11-24：擴充 `tools/real_whisper_inference_cancel_smoke.py`，可使用 `--cycles 2` 在同一 LocalServer 執行兩輪真實 Whisper small 推論取消，使用 Windows SAPI 合成語音。兩輪皆於第一個已解碼 segment 產生後觸發取消、HTTP DELETE 回傳 200、上傳原請求回傳 409、子程序退出、暫存目錄清除、任務槽釋放。實測印出 `PASS` 兩次且 Python 退出碼 0。測試仍不涵蓋多小時影音、跨硬體資源上限或真實家人教材。

2026-11-24：`tools/test_local_server.py` 增加同一 HTTP 服務連續三輪真實 Python 子程序取消與恢復測試。每輪檢查併行請求 409、DELETE 200、取消請求 409、子程序結束、暫存資料夾消失及任務槽釋放，最後以 mock 成功轉錄確認服務恢復。Python unittest 16/16 通過。這不涵蓋真實 Whisper 模型多次長影音取消，仍須獨立驗收。

2026-11-24：新增 `python -u tools/real_whisper_resource_smoke.py` 可選用 Windows 真模型資源量測。先前僅量啟動程序取得 4.8 MiB 等異常數字，已改為 Toolhelp32 追蹤整個程序樹，並用 Windows Process API 分別量測 Working Set 與 CPU 時間。約 45 秒 SAPI 合成中文語音以 faster-whisper small CPU int8 轉錄，退出碼 0，耗時 44.32 秒、154 次取樣、CPU 累積 165.41 秒、取樣記憶體峰值 1025.4 MiB、最多同時 2 個程序。CPU 是每程序觀測到的最高累積值合計，Working Set 是瞬時樹狀合計取最大值，不包含其他系統程序及模型快取；需另測多次取消、較長影音、跨硬體與資源上限。

2026-11-24：Windows localhost Whisper 子程序取消、逾時及關閉路徑使用 `taskkill /T /F` 對仍存活的根程序執行樹狀終止。新增真實 Python 父程序衍生睡眠子程序測試，取消後檢查兩者退出；`python -m unittest discover -s tools -p 'test_*.py'` 14/14、`npm test` 33/33 通過。仍待更長影音的 CPU／記憶體峰值及多次取消壓力測量。

2026-11-24：`python -u tools/real_whisper_inference_cancel_smoke.py`（Windows，需 `.venv` faster-whisper small 模型）使用約 45 秒 SAPI 合成中文語音，測試用 wrapper 在 Whisper 真實生成第一個 segment 時觸發 marker，確認子程序仍執行後立即 DELETE 取消。最終結果 PASS、exit 0，回傳 HTTP 409、Whisper 子程序退出、暫存資料夾移除、單一任務槽釋放。曾因測試 wrapper 的 marker 路徑錯誤無法觀測，修正後重跑才通過。此驗收覆蓋首段推論後取消，仍未測量連續長影音的記憶體／CPU 峰值、所有子孫程序與長時間重複執行穩定性。

2026-11-24：執行 `python -u tools/real_whisper_cancel_smoke.py`，以 `.venv` 真正啟動 Whisper 子程序、30 秒合成靜音 WAV 測試取消。結果 `PASS`、exit 0，驗證啟動後取消、HTTP 409、子程序退出、暫存資料夾清除、下一次合成工作可成功；另執行 `npm test` 33/33、`python -m unittest discover -s tools -p 'test_*.py'` 13/13、`py_compile` 及 `git diff --check` 通過。子程序在啟動後約 0.3 秒被取消，尚未觀測確切 Whisper 推論起點；仍須建立推論階段可觀測的長影音取消、子孫程序及資源峰值驗收。

2026-11-23：`python -u tools/browser_real_transcription_smoke.py`（Windows，`PLAYWRIGHT_CHROMIUM_EXECUTABLE` 指向已安裝 Headless Shell）以 SAPI 產生短合成中文 WAV，使用專案 `.venv` 的 faster-whisper 1.2.1／PyAV 16.1.0 及本機快取 small 模型，網頁實際觸發轉錄並產出非空辨識文字（20 字元）；人工校對後儲存，切換至另一位學習者的同名科目不顯示前者教材，切回前者恢復校對內容。輸出 `PASS`，程序退出碼 0。首輪測試在切換後立即斷言遇到非同步載入時序，改成等待指定教材內容出現後重跑通過。**未涵蓋**模型載入／推論取消、衍生程序與長影音資源上限，P0 維持未完成。

2026-11-23：`tools/test_local_server.py` 新增真正 Python 子程序的取消整合案例（非 mock），包含第二次同時請求回應 409、DELETE 回應 200、原請求回應 409、子程序退出、暫存目錄清理、任務槽釋放及下一次合成轉錄回應 200；只使用合成 WAV，不載入 Whisper 或私人教材。該案例不代表真正 Whisper 模型在 Windows 載入及推論時的取消與記憶體資源已通過。

2026-11-23：本機 HTTP 服務新增上傳 socket 15 秒閒置逾時及 `server_close()` 取消當前子程序。`python -m unittest discover -s tools -p 'test_*.py'` 12/12 通過，包含不完整上傳 Body 不佔用工作槽、關閉服務時發出取消與子程序終止通知；`npm test` 33/33 通過。這些是合成資料／mock 子程序驗證，尚未驗證 Windows 真 Whisper 子程序完全退出及長檔資源釋放。

新增 `tools/test_local_server.py`：採合成 WAV、mock Whisper 子程序，測 localhost API 的工作階段來源、Host/Origin/Token、非法格式、取消先於上傳、靜態檔白名單及完成後工作狀態；不下載模型，也不包含真實家人資料。`python -u tools/browser_transcription_smoke.py` 使用 Chromium Headless Shell 與 mock Whisper，實際點按影音上傳、一鍵轉錄、校對、指定科目儲存及轉錄中切換另一位學習者取消舊任務：`PASS`，Python 退出碼 0。**尚未證實**長影音效能、取消時所有 Windows 真實子程序退出及真實教材轉錄品質；完成前 P0 保持未結案。

2026-11-23：Windows SAPI（Microsoft Hanhan Desktop）產生短篇中文合成 WAV，以本機快取 `faster-whisper-small` 與隔離 `av 16.1.0` 執行 `python tools/transcribe_local.py`，退出碼 0，產生兩段有時間碼的 SRT：「今天我们学习中文。」及「这是人工合成的测试语音。」。原始合成語音為繁體中文，轉錄成簡體字；仍需人工校對。直接使用共用 Python 環境的 `av 19.0.2` 則遇 `av.open(metadata_errors=...)` 相容性錯誤；沒有更動共用 Python 套件。這是**真模型＋合成語音**驗收，不代表真實教材或長影音辨識品質已驗收。

Chromium 148 Headless Shell E2E 退出碼 0，新增驗證 SRT 解析、人工校對後來源保留、儲存與 JSON 備份來源、非法 SRT 拒絕、WebVTT 解析、跨學習者切換清除未儲存字幕及切回原教材。修復 `src/storage.js`、`src/core.js` 漏列字幕 MIME 類型與 `src/app.js` 校對字幕時意外清除來源。全部使用合成資料。

`python -m unittest discover -s tools -p 'test_*.py'`：SRT 產生器測試，含時間碼、空字幕、輸出既存拒絕。`npm test`：SRT/VTT 檔案驗證、字幕時間碼與來源保留。這些合成測試**不代表**真實 Whisper 模型語音辨識或瀏覽器端一鍵轉錄已通過；自動轉錄需另行安裝 `faster-whisper` 並使用真實影音人工校對驗收。

## 2026-11-25 Whisper 取消資源觀測

CI `45505627385` 揭露單次真 OS 子程序取消整合測試的 Handler `finally` 工作槽釋放競爭，單次測試改用既有五秒有界等待；等待超時仍失敗，需由更新後 CI 複核。

`tools/real_whisper_inference_cancel_smoke.py --cycles 3` 從子程序啟動後每 0.1 秒取樣程序樹，量測首次解碼前及取消清理階段的時間、取消前與全窗 Working Set 取樣峰值。每輪仍核對 HTTP DELETE 200／POST 409、子程序退出、暫存目錄刪除及工作槽釋放。CPU 為累積程序時間，無法代表分階段 CPU 成本。孤兒程序及長期負載仍待驗收。

2026-11-25 Windows 真實 faster-whisper small 三輪合成音訊驗證退出碼 0，三輪均 PASS。全窗 Working Set 取樣峰值依序為 1029.4／1027.2／1028.5 MiB，首次解碼前取樣數 312／288／266，啟動至首次解碼觀察約 43.77／41.61／37.45 秒，首次解碼觀察至清理約 0.91／1.11／1.05 秒；每輪子程序均退出、暫存目錄均清除。同期 Python unittest 16/16、Node 33/33 通過。

2026-11-25：Windows `test_orphan_descendant_is_killed_after_parent_exit` 使用真實 Python 父程序產生持續執行的子程序，父程序正常退出後關閉 Job handle，驗證子程序在五秒內消失。此為不載入 Whisper 的回歸測試，並未消除程序建立與 Job 指派之間的競爭窗口。

本次更新 Node 33/33、Python 17/17 與工具編譯檢查通過。另執行一次 `real_whisper_inference_cancel_smoke.py --cycles 1`，因 100 秒內未收到首次解碼訊號而失敗；尚無法確認是模型執行時間變異或 Job Object 整合造成。必須待真模型複測通過才可將此版列為完整的 Whisper 取消驗收。


## 2026-11-28 長音訊與 GPU 資源驗收

CPU 一小時合成音訊：未分段推論時 NumPy 配置 220 MiB float32 陣列失敗；改為 120 秒分段後仍超過 1800 秒 wall-clock 限制，未產生完整 SRT。已知三個程序 PID 均消失，暫存資料夾清理未另行核對。固定分段可能切斷語句或重置語境。

RTX 3060（12 GiB）、CTranslate2 4.9.1、faster-whisper 1.2.1：首次 GPU 推論缺少 cublas64_12.dll；在專案 .venv 安裝 cuBLAS 12.4.5.8、cuDNN 9.1.1.17、NVRTC 12.9.86，僅設定測試程序 PATH。30 秒真模型直接測試 11.72 秒、626 bytes SRT；正式 launch_worker 測試 9.75 秒、12 段字幕、最後字幕 29.18 秒、取樣程序樹 Working Set 峰值 769.6 MiB、最多 2 個程序，退出碼 0。已檢查實際音訊樣本數及字幕時間軸。此非 GPU VRAM 峰值或辨識準確率驗收。首次 3600 秒 GPU 工作產出 SRT，但字幕時間軸檢查失敗（exit 1，chunk 363b16）；原始錯誤段落未保留。已修正分段時間碼裁切及毫秒級重疊檢查，重新測試中；HTTP 仍預設 CPU。

本機轉錄單元測試 16/16 通過，資源 smoke 腳本編譯與 diff 檢查成功。完整 P0 尚未驗收。

本輪完整回歸（2026-11-28）：npm ci（42 套件、0 已知漏洞）、Node 35/35、JS 語法及 diff 檢查通過；Python unittest discover 共 36 項，35 通過、1 項跳過，程序退出碼 0（chunk fdcf42）。當時 GPU 測試尚在執行。

2026-11-28：Windows 真 Whisper small CPU 視訊 smoke（`tools/real_whisper_video_smoke.py`，合成中文語音與 FFmpeg 合成畫面），MP4 解碼 480256 樣本、WebM 480000 樣本；各 12 段字幕，末段 29.18 秒，程序退出碼 0（chunk b17443）。此為正式工作程序的短視訊驗收；網頁視訊及長視訊仍待驗收。

2026-11-28：時間軸修正後完整回歸：npm ci 安裝 42 套件、0 已知漏洞（Tesseract.js install-script 警告仍存在）；Node 35/35、Python 37 通過及 1 POSIX 跳過、JS 語法及 diff 檢查成功，退出碼 0（chunk 6190a1）。

2026-11-28：RTX 3060 真 Whisper small GPU 一小時合成中文語音複測通過（chunk a91ef0，exit 0）：3600 秒，979 段字幕，末段 3600.0 秒，耗時 535.77 秒，取樣程序樹 Working Set 峰值 1087.0 MiB，最多 2 程序，1969 次取樣。通過字幕非重疊、時間範圍與各分段涵蓋驗證。此為單台主機合成資料測試，未量測 VRAM 或辨識準確率；CPU 與長視訊仍待驗收。

2026-11-28：OCR 取消修正後，npm ci 安裝 42 套件、0 已知漏洞；Node 35/35、JS 語法及 diff 檢查通過（chunk 3e8b1b）。Chromium Headless Shell 149.0.7827.55 完整瀏覽器 E2E 通過，含掃描 PDF 跨科及跨人取消、教材隔離，並正常退出（chunk 2f0305，exit 0）。長時間循環與實際資源回收仍待驗收。

2026-11-28：新增 `tools/browser_ocr_resource_smoke.py`，Chromium Headless Shell 149.0.7827.55 以合成圖片執行 100 輪（100 次成功、100 次取消），47.28 秒，200 個 Worker 建立及銷毀事件均觀測到，每輪無殘留 Worker，無外部請求，瀏覽器正常退出（chunk 7c3094，exit 0）。每輪 GC 後頁面 JS heap 2.04→2.23 MiB；CDP 回報的 4 個 Windows 瀏覽器程序 Working Set 合計 253.29→267.03 MiB，Private Bytes 109.21→125.83 MiB。記憶體仍有緩升，不能證明長期穩定；上述為輪次結束取樣，非活動期間峰值或全程序樹退出確認。大型掃描及長時間測試待驗收。

2026-11-28：同版 Chromium Headless Shell 149.0.7827.55 真 OCR 1000 輪（成功與取消各 1000 次），485.37 秒，2000 個 Worker 建立及銷毀、每輪無殘留、無外部請求，瀏覽器關閉，exit 0（chunk c39e76）。原始紀錄首末輪（chunk 58887b）：GC 後頁面 JS heap 2.04→2.26 MiB；CDP 回報 4 個程序 Working Set 255.62→367.35 MiB、Private Bytes 112.55→225.00 MiB。Worker 生命週期通過，瀏覽器記憶體持續增加，尚未定位原因或證明長期穩定；未量測活動峰值及全程序樹退出。

2026-11-28：100 輪真 OCR 程序別診斷（exit 0，chunk f71d82，摘要 082337），47.39 秒，200 個 Worker 建立及銷毀，無殘留；JS heap 2.04→2.23 MiB。首末輪 Private Bytes：renderer 44.20→58.73、browser 23.20→24.14、GPU 25.07→25.24、network 19.88→20.51 MiB，合計 112.35→128.62 MiB。關閉 context 後 CDP 回報三個程序合計 57.41 MiB，renderer 不再列出；關閉 browser 後四個取樣 PID 均已退出。增量主要位於 renderer，原因及完整程序樹回收仍待驗證。

2026-11-28：同版 Chromium 每組獨立啟動，控制組各 100 輪、每輪 2 次操作（chunk 677b73、af19d8，exit 0）：空白、Canvas、原生 Worker 的 Private Bytes 增量分別為 0.89、3.15、8.67 MiB，renderer 增量分別為 0.70、3.15、5.77 MiB。獨立 Tesseract 每組 100 次操作（chunk 6bb260、97129e，exit 0）：僅初始化與終止、辨識成功、啟動辨識即終止，Private Bytes 增量分別為 22.71、25.14、21.81 MiB，renderer 增量分別為 12.62、15.16、12.68 MiB；每次均確認無殘留 Worker、無外部請求，瀏覽器關閉。取消組未等待辨識內部進度，故不是完整應用取消驗收。初始化組已出現大部分增量，顯示初始化／終止路徑值得優先調查；不同組操作數、合成圖與量測節奏有差異，不能直接相減歸因或判定洩漏。

2026-11-28：Chromium Headless Shell 149 大型合成掃描 PDF 網頁驗收（chunk d704ee，exit 0）。每頁 2480×3508 pixels，20 頁 2913184 bytes，8.87 秒完成，逐頁非空且頁碼順序正確，人工儲存後來源保留；21 頁 3059030 bytes，9.37 秒依 OCR 上限拒絕，原教材及來源未變更。兩次結束均無殘留 Worker、無外部請求且瀏覽器正常退出。CDP 四個程序結束取樣 Private Bytes 750.95／763.87 MiB，renderer 670.25／680.30 MiB，未量測活動峰值或多輪大型掃描的穩定性。


2026-11-28：OCR Canvas 在非同步影像編碼完成或失敗後歸零，Bitmap 關閉；PDF 每頁結束呼叫 cleanup，取消時等待 render Promise 結束後釋放 Canvas。npm ci、Node 36/36、JS 語法及 diff 檢查通過（4e5055），完整 Chromium E2E 通過（43d2e5）。大型合成 PDF（20 頁、2480×3508 pixels、3142694 bytes）在同一 Chromium context 連續三輪匯入、逐頁非空、頁序正確、來源儲存、無殘留 Worker 或外部請求，正常關閉（c3ec26，exit 0）。耗時 8.66/8.90/9.10 秒；GC 後四個 CDP 程序 Private Bytes 139.88/142.96/143.09 MiB，Working Set 804.85/799.70/799.05 MiB。首次測試等待條件未綁定檔名而失敗（774404），改為等待當輪預覽及已儲存來源後三輪成功。舊版測試合成檔大小不同，不能直接量化改善幅度；活動峰值與更長期穩定性未驗收。

2026-11-28：CPU small INT8 同一 30 秒合成中文音訊四組推論比較（chunks d592c1、49e515、9b6723，exit 0）。threads/beam 0/5、4/5、8/5、4/1 分別耗時 31.47、31.98、32.43、29.70 秒；字幕段數 12、12、7、12。8 threads 組文字出現重複語句缺漏，其餘三組輸出文字一致。單一短合成樣本不代表一般辨識準確率或長音訊效能；未修改正式推論參數。遠端 CI、CodeQL 均成功於 766391d（chunk c970f9）。

2026-11-28：CPU 批次推論候選測試（BatchedInferencePipeline、small INT8、beam 5、120 秒合成語音；chunk 8f3d78，exit 0）。batch 4/8 分別耗時 13.92/14.47 秒，各 5 段字幕、末段 120 秒、320 字元，輸出一致。但均將部分「二加三」辨識成 2-3，且末尾有不完整語句。速度有潛力，教材算式錯誤須處理；未採用為正式預設，尚須同長度基準與品質比較。

2026-11-28：CPU 批次候選初次 3600 秒測試（batch 4、預設執行緒）因 MKL 配置記憶體失敗，exit 1（648ed6）。改為 batch 2、CPU threads 4，VAD 最短靜音 100 ms、最長語音 30 秒、padding 200 ms；120 秒正式 worker PASS（a72673，exit 0），17.24 秒、4 段字幕、末段 120 秒、Working Set 取樣峰值 770.2 MiB。3600 秒正式 worker PASS（1e5c13，exit 0），合成重複中文 M4A 104493653 bytes、120 段字幕、末段 3600 秒、wall 416.19 秒、程序樹取樣累積 CPU 1611.7 秒、Working Set 峰值 984.3 MiB、最多 2 程序、1464 次取樣。指令為專案 .venv 的 `python -u tools/real_whisper_resource_smoke.py --duration-seconds 3600 --device cpu --batched`。目前為 opt-in CLI，HTTP 預設仍使用一般推論。合成重複語音及時間軸測試不能證明多樣教材辨識準確度；尚需品質比較、正式 HTTP 路徑及長視訊驗收。
回歸：npm ci 42 套件、0 已知漏洞（Tesseract postinstall 警告）；Node 36/36、Python 38 通過及 1 POSIX 跳過、JS 語法及 diff 檢查，exit 0（b2e958）。

2026-11-28：`python -u tools/browser_large_pdf_smoke.py --rounds 10` 使用 Windows Python（Pillow 13.0.0、Playwright）及 Chromium Headless Shell 149.0.7827.55，合成 20 頁 2480×3508 pixels、3153518 bytes PDF，同一 context 連續 10 輪（200 頁）全部通過，逐頁非空、頁序正確、來源儲存、無殘留 Worker 或外部請求，瀏覽器正常退出（session 58359，最後 chunk 89f489，exit 0）。每輪 9.19–13.33 秒，597 次活動取樣（約 150 ms 間隔另加 CDP 呼叫時間），四個 CDP 程序 Private Bytes 取樣峰值 331.04 MiB、Working Set 1008.56 MiB；每輪 GC 後 Private Bytes 136.55–146.03 MiB，末輪 145.57 MiB，Working Set 802.30–807.65 MiB。第六、七輪 Private Bytes 曾回落；有限輪次與取樣間隔不能證明無長期增長或捕捉瞬時絕對峰值。Windows 專用記憶體取樣、Chrome 關閉相容性仍待驗收。首次以專案 .venv 執行缺少 Pillow（d69b9c，exit 1），改用已安裝依賴的系統 Python 後成功。
2026-11-28：HTTP 服務新增啟動時選用 `--batched`，請求標頭不能改變推論模式。HTTP 回歸測試 19 項通過、1 項 POSIX 跳過（66d8e3）；真實 Chromium Headless Shell 與 Whisper 合成短語音驗收（`python -u tools/browser_real_transcription_smoke.py --batched`）退出碼 0（d9ecbc），20 字元，人工校對、儲存、跨學習者隔離與工作槽釋放成功。保留一般推論預設，長影音 HTTP 及多樣教材辨識品質待驗收。
2026-11-28：新增 `tools/real_whisper_http_smoke.py`，經正式 HTTP 上傳與授權、實際 CPU 批次 Whisper worker、SRT 回傳、完整時間軸及工作槽釋放驗證。30 秒合成語音 4.82 秒（513362，exit 0）；3600 秒 M4A 104493653 bytes、120 段字幕、末段 3600 秒、HTTP wall 387.77 秒（session 2804，a20256，exit 0）。合成重複語音的 HTTP 驗收不代表多樣教材的辨識品質；長視訊及跨硬體負載仍待驗收。

2026-11-28：HTTP 真模型 smoke 新增 `--format mp4`／`--format webm`，以 FFmpeg 產生合成影片並檢查實際解碼樣本及 100 MiB 限制。30 秒 WebM／MP4 均產出 1 段字幕、末段 30 秒（7d42b9、dc8efe，exit 0）。3600 秒 WebM（VP8/Opus，17759601 bytes）及 MP4（MPEG4/ALAC，104636873 bytes）均產出 120 段字幕、末段 3600 秒，HTTP wall 分別為 424.15、398.77 秒（session 64762，53d34c、0d4d79，exit 0）；正式工作槽已釋放。MP4 採 1 fps 並保留 ALAC，以控制檔案大小及避免 AAC padding 超過時間上限；未證明一小時 AAC、長影音瀏覽器或多樣教材的辨識品質。

2026-11-28：Windows Chromium Headless Shell 149、CPU 批次真 Whisper 瀏覽器驗收，使用 `tools/browser_real_transcription_smoke.py --batched --format <webm|mp4|m4a> --duration-seconds 3600`。WebM 17759601 bytes、433.02 秒、11010 字元（d34753，exit 0）；MP4 104636873 bytes、419.07 秒、9994 字元（135611）；M4A 104493653 bytes、702.14 秒、9994 字元（2425eb，MP4/M4A 共用程序 exit 0）。三種均實際 POST 200、120 段字幕、末段 3600 秒、人工校對儲存、跨學習者隔離及工作槽釋放通過。短 WAV 回歸 20 字元、6.29 秒（56fa93，exit 0）。合成重複語音及時間軸不代表辨識準確率，亦未驗證影片播放相容性或長影音跨科隔離。


2026-11-28：修正版 CPU 批次使用明確 VAD 區段、1000 ms 最短靜音、30 秒切片、200 ms padding 與 word timestamps。首次一小時回歸因零長度字幕失敗（9f029b，exit 1）；診斷定位第 14 個 120 秒視窗，前段 27.88 秒、零長度段 28.62 秒（6801be）。保留文字並將前段延伸至模型回傳時間點後，3600 秒正式 worker PASS（3892da，exit 0）：1437 段、末段 3599.92 秒、wall 1024.15 秒、程序樹 CPU 3379.83 秒、Working Set 991.7 MiB、最多 2 程序、3426 次取樣。短中文品質測試（7adcc7，同程序 exit 0）：標準與批次均正規化文字完全相符、算式正確、4/4 語句涵蓋；時間對齊 2/4 與 4/4，耗時 7.88 與 13.35 秒。僅為合成語音，批次仍 opt-in；修正版瀏覽器長影音、代表性品質與跨硬體待驗收。完整回歸（37f52f，exit 0）：Node 36/36、Python 工具 39 通過及 1 POSIX 跳過、freshness 19/19、npm ci 42 套件且 0 已知漏洞（Tesseract postinstall 警告）、JS 語法與 diff 檢查成功。

2026-11-29：修正版 CPU 批次 3600 秒 WebM 真 Whisper 瀏覽器測試（`python -u tools/browser_real_transcription_smoke.py --batched --format webm --duration-seconds 3600`）PASS，session 68557、chunk 84eadd、exit 0。17759601 bytes、1444 段字幕、末段 3599.92 秒、11915 字元、wall 1403.55 秒；校對儲存、同一學習者跨科目與不同學習者同科目隔離、工作槽釋放通過。合成語音，未證明代表性辨識品質、播放相容性或修正版 M4A/MP4 長影音。

2026-11-29：修正版 CPU 批次 3600 秒 M4A 真 Whisper 瀏覽器測試（`python -u tools/browser_real_transcription_smoke.py --batched --format m4a --duration-seconds 3600`）PASS，session 17161、chunk 4acee7、exit 0。104493653 bytes、1437 段字幕、末段 3599.92 秒、11839 字元、wall 1115.47 秒；校對儲存、同一學習者跨科目與不同學習者同科目隔離、工作槽釋放通過。合成語音；代表性品質、播放相容性與修正版 MP4 長影音仍待驗收。

2026-11-29：修正版 CPU 批次 3600 秒 MP4 真 Whisper 瀏覽器測試（`python -u tools/browser_real_transcription_smoke.py --batched --format mp4 --duration-seconds 3600`）PASS，session 33541、chunk a91c21、exit 0。104636873 bytes、1437 段字幕、末段 3599.92 秒、11839 字元、wall 1005.36 秒；校對儲存、跨學習者及跨科目隔離通過。合成語音；代表性品質、跨硬體負載及播放相容性仍待驗收。

2026-11-29：新增合成教材品質矩陣，執行 `.venv/Scripts/python.exe -u tools/real_whisper_quality_matrix.py`（session 60677，chunks 3cb1f5、c01a2d、bce2c3，exit 1）。Windows Hanhan Desktop 單一聲線，6 句、3 秒間隔，CPU small INT8、4 threads，正常語速／快速／慢速加 15 dB 白噪音，各比較標準及批次。原始正規化 CER 分別為 9.38/10.94%、10.94/10.94%、12.50/12.50%；算式均正確，完整語句與時間對齊（±1 秒）分別為 2/4、1/4、4/4 句（每組共 6 句）。預設 CER 門檻 15/15/25%、對齊至少 5/6，六組均未達聯合門檻。原評分將「一百八十」與「180」、「零」與「0」視為不同，且整句命中同時受詞彙與時間碼影響；這些限制須獨立量測。實際術語錯誤仍包括攝氏誤辨為設施／涉室，以及內角和漏字或誤辨。未完成代表性品質驗收，不據此改預設。

2026-11-29：同一品質矩陣補充明確數字等價、整句涵蓋、術語命中及原始時間碼（session 81865，chunks 895363、81c472、a60d28、ad1606、5700b2，exit 1）。保留原始門檻，補充指標要求四個術語均命中。正常／快速／噪音的標準與批次等價 CER 分別為 3.17/3.17%、4.76/3.17%、6.35/6.35%；完整語句涵蓋分別為 5/5、4/5、4/4，時間對齊 2/5、1/5、4/4（各組滿分 6）；術語命中 3/3、2/3、2/2（各組滿分 4）。兩套聯合門檻均 0/6，算式均正確。標準模式在乾淨／快速語音存在過長的字幕時間段，批次較接近真實語音區間，但兩模式皆誤辨「內角和」，噪音下亦誤辨「攝氏」。未調降門檻或修改生產模式。新增兩個評分回歸測試，`python -m unittest discover -s tools -p test_whisper_quality_matrix.py -v`（b0992a，exit 0）通過，涵蓋數字等價、錯誤術語、錯誤數值及時間對齊。單一合成聲線不足以證明代表性品質。

2026-11-29：多聲線探查（session 46978、6611；chunks e55cb3、98541d、021ca0）發現 Hanhan Desktop、Yating、Zhiwei 產生完全相同的 622975 個解碼樣本，SHA-256 為 `6df17e300d51b6a9ca0119ad9428c64295207ee313f15654f3ba813800de736a`。實際 PowerShell SelectVoice 僅 Hanhan Desktop 成功，後兩者因非終止型錯誤回退預設聲線，相關辨識結果不計作獨立聲線。修正評測腳本為選取錯誤立即中止、核對實際語音名稱、以解碼樣本 SHA-256 拒絕重複條件，分別回報兩套聯合門檻且皆須通過。無效語音實機負向測試及重複樣本測試連同既有評分測試 4/4 通過（dc5371，exit 0）。完整本機回歸（session 45383，f7e66d、3828a5、9fca43、d4dff7，exit 0）：`npm ci` 安裝 42 套件、audit 0（Tesseract postinstall 提示）；`npm test` 36/36；所有 src/tests JS 語法檢查成功；`.venv/Scripts/python.exe -m unittest discover -s tools -p 'test_*.py'` 47 通過、1 POSIX 跳過；`.venv/Scripts/python.exe -m unittest discover -s tests -p test_dependency_freshness.py` 19/19；diff 檢查通過。尚未取得獨立中文聲線及更高品質模型的實測證據，P0 未完成。

2026-11-29：同一六組合成語音矩陣改用 medium CPU INT8、4 threads（session 25768，chunks 131de3、1530b7、afa5a8、0f4e39、4c3a11，exit 1）。標準／批次原始 CER 各情境均為 7.81/10.94%，等價 CER 1.59/4.76%；正常、快速、噪音對齊分別 2/4、2/4、5/4（滿分 6），術語均 3/2（滿分 4），算式全部正確。耗時分別 20.00/71.13、21.12/78.15、17.64/61.91 秒。原始門檻 1/6，等價聯合門檻 0/6；仍有內角和、攝氏誤辨。未修改正式模型。測試僅限單一合成聲線。

2026-11-29：同一合成語音矩陣以 RTX 3060、large-v3-turbo CUDA INT8_FLOAT16 比較標準與批次（session 93304，0ca0d2，exit 1）。正常／快速／噪音原始 CER 7.81/12.50%、7.81/10.94%、10.94/10.94%；等價 CER 1.59/6.35%、1.59/4.76%、4.76/4.76%；對齊均 1/4，兩套門檻均 0/6。另啟用標準模式 word_timestamps（session 86951，9bb976、92cbca、56fc0e、b3e82b，exit 1），相同音訊雜湊與 CER，對齊提升為 5/4、5/4、2/4，耗時 2.23/2.26、1.37/2.24、1.45/2.30 秒；原始門檻 2/6，等價門檻 0/6。仍有攝氏及內角和誤辨。測前 GPU 可用 7423 MiB，未量測峰值 VRAM；CPU 與 GPU 時間不可直接歸因於模型差異。單一合成聲線、評測限定設定，正式預設不變。

2026-11-29：Medium GPU 詞級時間戳品質矩陣（RTX 3060、CUDA INT8_FLOAT16，session 10811，b356d6，exit 1）。正常／快速／噪音的標準與批次 CER 分別為 7.81/10.94%、7.81/10.94%、9.38/10.94%；等價 CER 1.59/4.76%、1.59/4.76%、3.17/4.76%；對齊 5/4、5/4、4/4，耗時 3.66/2.89、3.83/3.12、3.47/3.31 秒。原始門檻 2/6、等價門檻 0/6，仍有術語誤辨；正式預設及門檻未改。Small CPU 標準詞級時間戳補充實驗（session 50304，003198，exit 0 為實驗完成）三情境原始 CER 9.38%、10.94%、12.50%，等價 CER 3.17%、4.76%、6.35%，對齊 5/6、4/6、4/6，原始門檻 1/3、等價門檻 0/3。

WinRT 三個 zh-TW 聲線 Hanhan、Yating、Zhiwei 已合成兩句獨立音訊（9276ed），解碼樣本數 103442、99090、112640，SHA-256 各異。兩句探查的 Turbo GPU 等價 CER 均 15%（63cd55），Medium GPU 分別 5%、15%、5%（f9de14）；仍有內角和誤辨，兩句合成語音不足以驗收代表性品質。完整本機回歸 session 15587（b28e65、56cca8，exit 0）：npm ci 42 套件、audit 0；Node 36/36，JS 語法檢查成功，Python 工具 49 通過、1 POSIX 跳過，freshness 19/19，diff 檢查成功。P0 未完成。

2026-11-29：WinRT 三聲線完整六句矩陣（session 47780，a91cc3，exit 1），Medium CUDA INT8_FLOAT16，標準詞級時間戳及批次模式。Hanhan、Yating、Zhiwei 解碼音訊 SHA-256 各異；三聲線標準／批次原始 CER 均為 7.81/10.94%，等價 CER 1.59/4.76%，對齊 5/4（滿分 6），術語 3/2（滿分 4），耗時 2.95–3.69 秒。原始門檻 3/6、等價門檻 0/6；內角和仍誤辨，批次亦誤辨攝氏。新增 --winrt-voices 以固定三聲線、精確比對語言及 voice ID，拒絕重複音訊，保留原模式與門檻。仍缺獨立語句、自然人聲、跨硬體品質及負載證據。前版 e0b2603 遠端 CI 與 CodeQL 皆成功（2bb48e）。

2026-11-29：WinRT 評測擴充完整回歸（session 8918，1dba02、043eb4，exit 0）：npm ci 安裝 42 套件、audit 0，Node 36/36，JS 語法檢查成功，Python 工具 51 通過、1 POSIX 跳過，freshness 19/19，diff 檢查成功。P0 品質門檻仍未達標。

2026-11-29：獨立六句合成教材探查（session 18163，chunks f14323、877a60、0ed1e2、e34285、f0f6ff，exit 0 為實驗正常結束）。WinRT Hanhan、Yating、Zhiwei 各有不同解碼音訊 SHA-256，RTX 3060 CUDA INT8_FLOAT16，標準詞級時間戳與批次，無參考答案提示。語句：四加五等於九。七減三等於四。／蒸發會使液態水變成水蒸氣。／電流通過導體會產生磁場。／分母相同的分數可以直接相加分子。／月球的引力會影響海洋潮汐。／請比較兩種方法的優點與缺點。評分採既有正規化加本組繁簡字與九的數字等價，CER ≤15%、±1 秒整句對齊至少 5/6、兩算式與蒸發、磁場、分母、潮汐全部命中。Medium 標準／批次 CER（Hanhan、Yating、Zhiwei）0/0%、0/1.37%、0/0%；對齊 6/6、6/5、6/6；耗時 2.81–3.96 秒，6/6 通過。Turbo CER 4.11/2.74%、4.11/4.11%、4.11/2.74%；對齊 3/4、3/3、3/4，耗時 1.30–3.24 秒，0/6 通過。兩模型算式及四術語皆命中。此組為一次性探索腳本，尚未納入可重現 CLI；繁簡映射不完整，CER 及對齊同時受字形差異影響。原六句門檻仍未達標，未調整正式預設；自然人聲、跨硬體與峰值 VRAM 待驗收。

2026-11-29：獨立教材已納入 `tools/real_whisper_quality_matrix.py --heldout --winrt-voices --model medium --device cuda --compute-type int8_float16 --standard-word-timestamps`，另以 `large-v3-turbo` 重跑。Medium session 34279（bca3e6，exit 0），兩套門檻皆 6/6，CER 0–1.37%，對齊 5–6/6，3.10–4.68 秒；Turbo session 13772（e0a0b2，exit 1），兩套門檻皆 0/6，CER 2.74–4.11%，對齊 3–4/6，1.67–2.64 秒。三聲線各自音訊雜湊與探索結果一致；原基準門檻未達標，合成教材不能代表自然人聲，尚缺 VRAM 峰值及跨硬體證據。完整回歸 session 3045（feca31、c0d0a2、e052f3，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示），Node 36/36、JS 語法檢查成功，Python 工具 52 通過、1 POSIX 跳過，freshness 19/19。P0 未完成。

2026-11-29：RTX 3060（12 GiB，driver 621.40）Small CUDA INT8 批次 180 秒合成中文 M4A 實測，session 83264（ba8af1，exit 0）：75 段字幕，末段 180 秒，耗時 18.41 秒，程序樹 CPU 32.19 秒、Working Set 882.8 MiB、最多 2 程序。以 Windows GPU Process Memory CIM 計數器依當次程序樹 PID 篩選，17 次取樣、14 次有資料，專用／共用／已提交記憶體各自取樣峰值 622.86／78.00／700.86 MiB。此為臨時量測腳本，非硬性資源上限或連續峰值，較大模型、長影音及跨硬體仍待驗收。P0 未完成。

2026-11-29：資源 smoke 新增 --model 與 --gpu-memory。Medium CUDA INT8 批次 180 秒合成 M4A（session 32950，1a700b，exit 0）：8 段字幕、末段 179.97 秒、wall 16.22 秒、程序樹 CPU 20.53 秒、Working Set 1532.7 MiB、最多 2 程序；GPU 8 次取樣、7 次有資料，專用／共用／已提交記憶體各自取樣峰值 1486.86／78.00／1564.86 MiB。指令：專案 .venv 的 `python -u tools/real_whisper_resource_smoke.py --duration-seconds 180 --device cuda --model medium --batched --gpu-memory`。採樣透過 Windows CIM 依 PID 聚合，為間歇取樣，非連續峰值或硬上限。GPU 計數器解析與失敗傳遞單元測試 3/3（44a25b，exit 0）。代表性品質及跨硬體驗收未完成。

2026-11-29：Medium CUDA INT8 批次 3600 秒合成中文 M4A（session 62426，2ed739，exit 0），104493653 bytes、188 段字幕、末段 3599.98 秒，通過時間軸及各區間涵蓋檢查；wall 195.50 秒、CPU 249.30 秒、Working Set 1765.8 MiB、最多 2 程序、395 次程序取樣。GPU 100 次取樣、97 次有資料，專用／共用／已提交記憶體各自取樣峰值 1486.86／78.00／1564.86 MiB。重現指令：專案 .venv 的 `python -u tools/real_whisper_resource_smoke.py --duration-seconds 3600 --device cuda --model medium --batched --gpu-memory`。單機合成重複語音，未證實代表性品質、連續峰值或跨硬體資源限制。完整回歸 session 68467（1f53e9、8da4b2，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 允許清單警告）；Node 36/36、JS 語法、Python 工具 55 通過／1 略過、freshness 19/19、diff 檢查成功。P0 未完成。

2026-11-29：兩支 Whisper 評測共用完整算式比對，拒絕多位數誤命中、小數尾碼及延伸算式；保留空白與標點提供的邊界。專項 10/10（52f68e），完整回歸 session 92934（5f57db、60d364、5e788d、7594fa，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示）、Node 36/36、JS 語法、Python 工具 56 通過及 1 POSIX 跳過、freshness 19/19。既有真模型品質結果仍須以修正評分重新驗證。P0 未完成。

2026-11-29：修正獨立字幕算式無分隔串接造成誤判（原 GPU 重測 0/6，6c5aa3，exit 1）。兩支評測保留字幕空白，數值邊界與品質門檻不變。專項 11/11（e14695、8d2b02）；Medium CUDA INT8_FLOAT16、WinRT 三聲線、heldout 標準與批次共六組，原始及等價門檻均 6/6（session 6171，6befeb，exit 0），CER 0–1.37%、對齊 5–6/6、算式與四術語全部命中。完整回歸（b54467，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示）、Node 36/36、JS 語法、Python 57 通過及 1 POSIX 跳過、freshness 19/19。仍為合成語音；原教材矩陣、自然人聲及跨硬體驗收待完成。

2026-11-29：heldout 補足導/导、兩/两等價映射，保留氣/汽實際誤辨及時間戳門檻。RTX 3060 Turbo CUDA INT8_FLOAT16 三聲線標準/批次矩陣（session 9678，1d475c，exit 1）兩套門檻均 5/6，CER 0–1.37%、對齊 4–6/6、耗時 1.54–2.78 秒，Hanhan 標準模式未達標（涵蓋 5/6、對齊 4/6），其餘五組通過。完整回歸 session 14119（1dad3f、843109，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示）、Node 36/36、JS 語法、Python 工具 58 通過及 1 POSIX 跳過、freshness 19/19。正式預設與門檻不變，原教材矩陣、自然人聲及跨硬體仍待驗收。

2026-11-29：RTX 3060 Turbo CUDA INT8 批次資源實測，使用 tools/real_whisper_resource_smoke.py --device cuda --model large-v3-turbo --batched --gpu-memory，合成重複中文語音。180 秒（session 27929，242c6b，exit 0）：39 段字幕、末段 179.87 秒、wall 15.48 秒、CPU 20.12 秒、Working Set 峰值 1114.4 MiB、最多 2 程序、GPU 6/6 次有資料。3600 秒（session 42779，52a85a，exit 0）：104493653 bytes、977 段字幕、末段 3599.98 秒、wall 158.24 秒、CPU 232.23 秒、Working Set 峰值 1945.0 MiB、最多 2 程序、339 次程序取樣、GPU 83/86 次有資料。兩輪專用/共用/已提交 GPU 記憶體各自取樣峰值均 1454.86/78.00/1532.86 MiB。單機取樣，非硬性上限，代表性品質與跨硬體尚待驗收。717eb91 遠端 CI 46181912173、CodeQL 46181912107 均 success（4646e9）；此前 open alerts 0（9e8054）。P0 未完成。

2026-11-29：Windows 宿主異常退出回歸（test_job_owner_abrupt_exit_terminates_descendants）：獨立合成宿主透過正式 launch_worker 建立 worker 與其子程序，以原子標記確認兩個不同 PID 並取得同步權限 handle；終止宿主後兩者在各自五秒內結束。專項 1/1（4c6917，exit 0）。完整回歸 session 2150（beb904、3a3173、380159，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示）、Node 36/36、JS 語法、Python 工具 59 通過及 1 POSIX 跳過、freshness 19/19、diff 檢查成功。此測試使用合成宿主與子程序，完整 HTTP 宿主異常退出、暫存檔清理、斷電及 POSIX 等價治理仍待驗收。P0 未完成。

2026-11-29：正常 HTTP 服務關閉時，等待活動請求釋放程序、工作槽與暫存目錄，等待上限 16 秒，超時輸出未確認清理提示；關閉期間拒絕新工作。新增實際 HTTP 合成 WAV 與真 Python 子程序回歸，原測試失敗（12a6df，exit 1），修復後專項 25 通過、1 POSIX 跳過（7244b7，exit 0）。完整回歸 session 43072（171590、cdb327，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示），Node 36/36、JS 語法、Python 工具 60 通過、1 POSIX 跳過、freshness 19/19，diff 檢查通過。此測試覆蓋正常關閉中的活動子程序；尚未驗收持續慢速上傳、強制終止宿主時的暫存檔清理或實際 OS 拒絕終止。P0 未完成。

2026-11-29：正常服務關閉可中斷停滯的 HTTP 上傳，使用非阻塞 buffered read1、EOF 判定與取消旗標輪詢，保留 15 秒無資料逾時；合成 WAV 部分上傳測試確認 5 秒內關閉、HTTP 409、工作槽與暫存目錄清除、未啟動 worker。專項 26 通過、1 POSIX 跳過（011e94、0e7658，exit 0）。完整回歸 session 52468（d9fd3b、f208d8、b71bb6、915426，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示），Node 36/36、JS 語法、Python 工具 61 通過及 1 POSIX 跳過、freshness 19/19、diff 檢查通過。持續慢速傳輸與宿主強制退出仍待驗收。P0 未完成。

2026-11-29：實際 loopback HTTP 分段慢速上傳（初始 WAV 檔頭、五次 128 bytes 分段、每次間隔 100 ms）期間以 DELETE 取消，回覆 200／409、工作槽釋放且未啟動轉錄 worker；專項 27 通過、1 POSIX 跳過（ee0151、58e206，exit 0）。此測試覆蓋慢速上傳取消，未證實持續傳送的總時限。P0 未完成。
完整回歸 session 32882（06f405、0cc63e、a8e047、6d03d5，exit 0）：Node 36/36、Python 工具 62 通過／1 POSIX 跳過、freshness 19/19、JS 語法及 diff 檢查通過；npm ci audit 0（Tesseract postinstall 提示）。

2026-11-29：新增 300 秒上傳總時限，保留 15 秒閒置時限與取消優先。實際 loopback HTTP 分段上傳以縮短至 1.5 秒的總時限驗證 HTTP 408、暫存目錄清除、工作槽釋放、未啟動 worker；專項 28 通過、1 POSIX 跳過（f572d9，exit 0）。P0 未完成。
完整回歸 session 95963（244b86、17c902、0a357f，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示）、Node 36/36、Python 工具 63 通過及 1 POSIX 跳過、freshness 19/19、JS 語法及 diff 檢查通過。


2026-11-29：Windows HTTP 服務新增獨立暫存清理程序，接受教材前確認目錄識別，宿主退出後以管線 EOF 觸發清理及有限重試。部分 WAV 上傳及活動合成 worker（含子程序）強制終止宿主測試均確認暫存目錄清除、無關檔案保留；專項 3/3（63125d、657826，exit 0）。完整回歸 session 16160（232719、b78764，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示）、Node 36/36、Python 工具 65 通過及 1 POSIX 跳過、freshness 19/19、JS 語法及 diff 檢查通過。使用合成 worker，斷電、清理程序自身被終止、實際 OS 拒絕清理及 POSIX 等價治理仍待驗收。P0 未完成。

2026-11-29：補做同一台 Windows／RTX 3060 主機的 CPU 路徑品質矩陣，命令 `.venv/Scripts/python.exe -u tools/real_whisper_quality_matrix.py --heldout --winrt-voices --model medium --device cpu --compute-type int8 --standard-word-timestamps`，使用三種 WinRT 合成聲線、標準及批次模式共六組，Quality gates 6/6、Equivalent quality gates 6/6。CER 0–1.37%，對齊 5–6/6，算式及四項術語均命中；Yating 批次模式涵蓋 5/6 句，其餘五組 6/6。此結果補足 CPU/GPU 推論路徑比較，但仍是同一台主機及合成語音，不能視為跨硬體或自然人聲／原始教材驗收。P0 未完成。

2026-11-29：以專案 .venv 執行 `tools/browser_large_pdf_smoke.py --rounds 30`，Windows Chrome 158.0.8127.37，同一 context 連續匯入 30 輪合成 20 頁 PDF（600 頁，單檔 3153518 bytes）。全部通過逐頁非空、頁序、來源儲存、每輪無殘留 Worker、無外部請求，瀏覽器正常關閉（session 87377，chunks 98e75c、26314b、e93cb0、1b7861、5d2781，exit 0）。每輪 9.57–12.78 秒，Private Bytes／Working Set 活動取樣峰值 1230.18／978.24 MiB；GC 後 Private Bytes 854.28–887.10 MiB，首末輪 870.84→887.04 MiB。Chrome 七個 CDP 程序包含 GPU 程序，與先前 Chromium Headless Shell 四程序取樣不直接比較。有限輪次仍不足以證明長期無增長；本次未另外確認關閉後所有 OS PID。P0 未完成。

2026-11-29：原始六句合成教材矩陣追加 Medium CUDA INT8_FLOAT16 三種 WinRT 聲線標準及批次模式的 beam_size=8 診斷（臨時程序內參數覆寫，正式設定與門檻未改）。首次因 cublas64_12.dll 載入失敗（8bba60，exit 1），依既有程序 PATH 設定恢復後完成六組（session 69478，a9b998、eed4d5、6a31bc，exit 1）。原始門檻 3/6、等價門檻 0/6；標準 CER 7.81%、對齊 5/6，批次 CER 10.94%、對齊 4/6，仍有術語錯誤。未改善通過率，不採用此變更；未注入參考答案或放寬門檻。P0 未完成。

2026-11-29：原始六句合成教材三種 WinRT 聲線的 Medium CUDA INT8_FLOAT16 診斷，在標準模式暫時設定 condition_on_previous_text=False，批次模式維持原參數作比較（session 41988，03ee12、7e054c、185dc0，exit 1）。六組原始門檻 3/6、等價門檻 0/6；標準 CER 7.81%、對齊 5/6，批次 CER 10.94%、對齊 4/6，與既有基準一致。未採用此調整，正式參數及門檻維持不變。

2026-11-29：Microsoft Edge 158.0.4370.45，透過 PLAYWRIGHT_CHROMIUM_EXECUTABLE 指定已安裝的 Edge，執行 `.venv/Scripts/python.exe -u tools/browser_smoke.py`（session 4522，9c88f6、265719，exit 0）。完整合成資料瀏覽器 E2E 通過，包括教材匯入、PDF／DOCX、掃描及混合 PDF、OCR 跨科與跨學習者取消、來源與備份匯入匯出、隔離及無外部請求。兩輪 OCR worker 終止量測約 0.10 ms，瀏覽器正常關閉。此結果增加同一 Chromium 引擎的 Edge 實測證據，尚不代表 Firefox／WebKit 或其他硬體驗收。 本輪於 2026-11-29 再執行同一完整 E2E，Edge 回報 158.0.4370.45，SRT/VTT、PDF、DOCX、掃描及混合 PDF OCR、取消、隔離、匯出／匯入均通過，exit 0，`browser.close()` 正常返回。


2026-11-29：使用 Playwright 1.58.2 對 Firefox 159.0 與 WebKit 27.2 執行完整合成資料瀏覽器 E2E。兩者均通過 SRT/VTT 預覽、PDF/DOCX 擷取、掃描及混合 PDF OCR、科目／學習者切換取消、Worker 終止、備份匯出／匯入、跨學習者隔離與無外部請求檢查；`browser.close()` 均正常返回（兩次 exit 0）。測試以目前 `tools/browser_smoke.py` 原始流程在執行時選擇 Playwright Firefox/WebKit engine，未修改正式程式碼。瀏覽器安裝於本機 Playwright cache。此結果為合成資料完整 E2E，不代表真實教材／自然人聲品質或瀏覽器 OCR 執行中強制關閉的程序樹退出驗收。

2026-11-29：Windows Chrome 158.0.8127.37 執行 `tools/browser_ocr_close_smoke.py`，合成圖片實際啟動 Tesseract 辨識且 CDP 觀測到 1 個活動 Worker；關閉瀏覽器後 7/7 個取樣 OS PID 已退出（0.699 秒）。此證據限該次 Chrome 程序，未涵蓋其他瀏覽器或平台，也未直接觀測頁面 finally 回呼。
本輪完整回歸：npm ci 42 套件、audit 0（Tesseract postinstall allowlist 提示）；Node 36/36、Python 71 項中 65 通過與 6 項平台跳過（31.662 秒）、freshness 19/19、10 個 JS 檔案語法及 git diff --check 通過。第一次 Python 全套的 slow-upload deadline 測試耗時 4.885 秒超過 3 秒門檻，單項重跑 2.053 秒及完整重跑均通過，仍保留偶發時序風險。Linux cgroup 專項在 Windows 跳過；Ubuntu delegated systemd scope 的五項整合測試另見 GitHub Actions run 46247493934。P0 未完成。

2026-11-29：同一 Windows Chrome 158.0.8127.37 工作階段執行 `tools/browser_large_pdf_smoke.py --rounds 50`，連續匯入 50 份合成 20 頁掃描 PDF，共 1,000 頁、每份 3,153,518 bytes。50/50 輪均通過逐頁非空、頁序、儲存來源、每輪無殘留 Worker targets 及無外部請求檢查，最終結果 `PASS`、Python exit 0、`Browser closed`（chunk `37a41e`）；其後以 Get-Process 確認取樣的 7 個 OS PID（35632、13224、16164、39336、29448、49344、49492）均已退出（chunk `a9f238`）。第 50 輪耗時 30.86 秒，活動取樣 Private Bytes／Working Set 峰值 1,073.97／874.68 MiB，GC 後 Private Bytes 923.87 MiB、Working Set 722.26 MiB。第 11 輪 GC 後 Private Bytes 短暫達 981.88 MiB，當時出現 Chrome on_device_model 程序，下一輪回落。前 24 輪峰值最高約 1,242 MiB；第 25–50 輪峰值最高 1,129.74 MiB（第 42 輪），GC 後 Private Bytes 約 877.30–924.23 MiB。數值為 Chrome 多程序總和，包含 GPU 等程序，且為輪詢取樣值，不能代表 renderer 單獨用量或瞬間絕對峰值。此 50 輪合成資料壓力測試仍不代表原始教材、自然人聲品質、跨硬體或無限期長期穩定性驗收。P0 未完成。

2026-11-29：完整 Whisper Large-v3 CUDA INT8_FLOAT16 原始六句合成教材矩陣，三種獨立 WinRT zh-TW 聲線與標準詞級時間戳／批次模式（session 76958，chunks 2b51de、046e12、0f03f0，exit 1）。以既有 faster-whisper 下載 Systran 模型 snapshot edaa852ec7e145841d8ffdb056a99866b5f0a478，再執行 `tools/real_whisper_quality_matrix.py --model large-v3 --device cuda --compute-type int8_float16 --standard-word-timestamps --winrt-voices`。原始門檻 4/6、等價門檻 0/6；原始 CER 全為 9.38%、等價 CER 1.59–3.17%；Hanhan、Yating、Zhiwei 標準／批次原始對齊分別 2/5、5/5、3/5（滿分 6），算式皆正確，攝氏、光合作用、公轉皆命中，內角和六組皆誤辨為內角合。各組推論耗時 4.90–25.53 秒。較 Medium 原始門檻 3/6 略增，等價聯合門檻仍未改善；不變更正式預設或驗收門檻。僅為合成語音，仍缺自然人聲、原始教材及跨硬體驗收。P0 未完成。

2026-11-29：在目前未提交工作樹重新執行 Windows Chrome OCR 執行中關閉驗收（`.venv/Scripts/python.exe -u tools/browser_ocr_close_smoke.py`，Chrome 158.0.8127.37，exit 0）。CDP 確認 1 個 Tesseract OCR Worker target 存活時直接關閉瀏覽器，7/7 個 Chrome OS PID 均退出，`browser.close()` 耗時 0.478 秒。此輪完整回歸亦通過 Node 36/36、Python 71 項（65 通過、6 項平台專用略過，29.232 秒）、相依 freshness 19/19、`src/` 與 `tests/` JavaScript `node --check` 及 `git diff --check`。本機 WSL 查核未提供可用 Linux 發行版，Linux cgroup v2 仍以 Ubuntu delegated CI 實測為證。上述瀏覽器資料為合成圖片，未證明自然人聲、原始教材、跨硬體或長期無限期穩定性。P0 未完成。

2026-11-30：Windows RTX 3060 執行 `.venv/Scripts/python.exe -u tools/real_whisper_resource_smoke.py --duration-seconds 3600 --device cuda --model medium --gpu-memory`，Medium CUDA INT8 標準（非批次）模式，使用 3,600 秒合成重複中文語音，來源 104,493,653 bytes。Session 64924（chunk c01e4d）回傳 PASS、exit 0，628 個字幕段落、末段 3600.0 秒；實際推論耗時 1,331.97 秒，取樣程序樹 CPU 1,453.42 秒、Working Set 峰值 1,853.5 MiB、最多 2 個取樣程序、2,323 次取樣；GPU 584/584 次有計數器資料，專用／共用／總 committed GPU 記憶體取樣峰值 1,966.86／78.00／2,044.86 MiB。退出後另以 Get-Process 核對取樣的 4 個 OS PID（70580、54420、5012、29124）均已退出，該次暫存目錄已清除，GPU 使用量回到 3,938 MiB、使用率 0%（chunk 71b02e）。單機合成資料的長影音時間軸及退出清理驗收通過，尚不能代表原始教材品質、自然人聲、跨硬體或無限期穩定性。P0 未完成。

2026-11-30：Large-v3 CUDA INT8_FLOAT16 原始六句 WinRT 三聲線標準詞級時間戳及批次模式，臨時覆寫 beam_size=10、condition_on_previous_text=False，不使用參考答案提示。首次 CUDA DLL 載入失敗（4311b8，exit 1），依既有 NVIDIA bin 程序 PATH 設定恢復後完成六組（session 89253，chunk b7e5a4，exit 0 為診斷程序正常結束）。原始門檻 4/6、等價門檻 0/6，均與既有 Large-v3 結果相同；原始 CER 9.38%、等價 CER 1.59–3.17%，原始對齊 Hanhan 2/5、Yating 5/5、Zhiwei 4/5，內角和六組皆未命中，其餘三項術語均命中，耗時 3.54–7.16 秒。未採用參數變更，正式預設與驗收門檻不變。自然人聲、原始教材、跨硬體及原始矩陣品質仍待驗收。P0 未完成。

2026-11-30：新增手動 Linux 真 Whisper 驗收 workflow（60 分鐘合成中文 M4A、CPU Small 批次 HTTP、委派 cgroup、CPU／記憶體及退出檢查）。尚待 GitHub Actions 實際執行，不列為通過。

2026-11-30：Linux delegated cgroup v2 真 Whisper 實測（commit `18506d032a92a1c9870c73da5b15bae89ca83c58`，[Actions run 46329736747](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46329736747)，job 141556553455）成功。CPU Small 批次 HTTP 使用 3600 秒合成中文 M4A（91,535,719 bytes），產生 183 段字幕，末段 3599.92 秒，wall 407.58 秒，worker memory.peak 1,090,482,176 bytes，CPU 796.30 秒，oom_kill 0，worker cgroup 清理通過。維持 8 PID、4 GiB、14400 秒 CPU、1800 秒 wall 限額；pids.events max=774，表示曾觸及 PID 限額，成因待查，不能視為無資源競爭。先前 runs 46327173284/46327342855 因 fixture 超過 100 MiB 失敗，46327995619 為 worker 非零退出，46328574188/46329197158 為 libgomp 建立執行緒失敗。改用 12 kHz ALAC、限制 worker 環境執行緒及 Linux CPU inference threads=2 後取得本次成功紀錄。同一 commit 的 CI 46329736795、CodeQL 46329736748 均成功。合成資料尚不代表自然人聲及跨硬體驗收；P0 未完成。

2026-11-30：為降低 Linux cgroup PID 競爭，PyAV 音訊解碼設定單執行緒，原有 PID 上限不變。Windows 實際 MP3/M4A/MP4/WebM 解碼回歸以模擬 Linux 平台條件執行新分支，轉錄單元測試 20/20 通過；Linux 實機 PID 事件影響待再次執行真模型 workflow 確認。

2026-11-30：單執行緒 PyAV 修正版 commit 92c5dd1ebf2c76c315e26e2f08212f48d6005417，[Actions run 46331091382](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46331091382)，job 141560828073，exit 0。相同 3600 秒合成 M4A（91,535,719 bytes）產出 183 段，末段 3599.92 秒，wall 405.01 秒，memory.peak 1,090,600,960 bytes，CPU 791.12 秒，oom_kill 0，worker cgroup 清理成功。pids.events max=754（前次 774），仍有 PID 限額競爭；不同 runner 間的小幅差異不能歸因於單執行緒解碼。相同 SHA 的 CI 46331075474、CodeQL 46331075461 均成功。P0 未完成。

2026-11-30：Linux PID diagnostic baseline, commit `8b6b107a62d3defd6030f2ba195df2e589dc3d77`, [Actions run 46332736450](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46332736450), job 141566061461, success. Synthetic 60-second M4A (1,527,302 bytes), 3 cues, final cue 60.0 s, wall 12.32 s, worker memory.peak 780,042,240 bytes, pids.events max=19; strace reported 19 EAGAIN clone3 failures with ONNX Runtime native frames in the sampled stacks. Exact internal thread-pool source remains unverified. Windows diagnostic (chunk d58627, exit 0): original Silero VAD session pool and global pool (intra/inter=1, use_per_session_threads=False) yielded identical SHA-256 for 64 outputs on one deterministic synthetic noise fixture. This does not establish Linux PID improvement or representative transcription quality. P0 remains open.


2026-11-30：Linux VAD global pool opt-in diagnostic, commit `ebe21bff4824f765aa3d762d0fb2bec4e8c59025`, [Actions run 46334868074](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46334868074), job 141572759342, success. Same 60-second synthetic M4A (1,527,302 bytes), 15 cues (baseline 3), final cue 60.0 s, wall 13.63 s (baseline 12.32), memory.peak 996,970,496 bytes (baseline 780,042,240), pids.events max=75 and 75 EAGAIN (baseline 19), oom_kill 0, worker cgroup cleanup confirmed. The ORT warning confirmed global pool use. This comparison provides no evidence of improvement and does not establish causal attribution across runners; the experimental option was removed, preserving the default path and original PID diagnostic. P0 remains open.

2026-11-30: Added opt-in Linux CPU single-thread PID diagnostic (default remains two threads; PID limit unchanged). Focused transcription unit tests: 21/21, exit 0 (chunk d9b2a5). Real Linux diagnostic remains pending; P0 remains open.

2026-11-30: Linux CPU single-thread diagnostic, commit 5fc52d332075818f98620f7407659c2e09ad5d1b, Actions run 46336094394, job 141576658548, success. Same synthetic 60-second M4A (1,527,302 bytes): 15 cues, final cue 60.0 s, wall 13.87 s, memory.peak 982,142,976 bytes, pids.events max=0, oom_kill=0, worker cgroup cleanup confirmed. Baseline: 19 PID events, 3 cues, wall 12.32 s, memory.peak 780,042,240 bytes. Different runners and cue counts preclude causal or quality conclusions. CI 46336094117, CodeQL 46336094093 and Dependency freshness 46336094082 succeeded. Opt-in now also supports full 3600-second acceptance; production default unchanged. Full single-thread run pending; P0 remains open.

2026-11-30: Full Linux CPU single-thread acceptance, commit a1ebc056ef48c5dfdc6ed499f252a30716bb7561, [Actions run 46336448079](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46336448079), job 141577774024, success (watch exit 0, log retrieval exit 0). Same 3600-second synthetic M4A (91,535,719 bytes): 183 cues, final cue 3599.92 s, wall 758.79 s, memory.peak 1,083,523,072 bytes, CPU 757.85 s, pids.events max=0, oom=0, oom_kill=0, worker cgroup cleanup confirmed. Two-thread baseline run 46331091382: 405.01 s, 183 cues, final cue 3599.92 s, 754 PID events, no OOM and cleanup confirmed. Single-thread wall time increased by 87.35%; different runners limit causal inference. Retain two-thread production default for throughput and the single-thread opt-in for diagnostics; equal cue counts do not establish recognition quality. P0 remains open for original quality matrix, representative natural speech and cross-hardware acceptance.

2026-11-30：Large-v3 CUDA FLOAT16 原始六句合成教材矩陣，RTX 3060（三聲線 WinRT zh-TW、標準詞級時間戳及批次，啟動前可用 VRAM 7805/12288 MiB）。命令 `.venv/Scripts/python.exe -u tools/real_whisper_quality_matrix.py --model large-v3 --device cuda --compute-type float16 --standard-word-timestamps --winrt-voices`，僅程序 PATH 補入 NVIDIA bin（session 24653，chunks 48ecac、9ee61e、ac0768、e1f8d2，exit 1）。原始門檻 4/6、等價門檻 0/6；原始 CER 9.38%，等價 CER 1.59–3.17%，算式 6/6 正確，Hanhan、Yating、Zhiwei 標準／批次原始對齊 2/5、5/5、3/5（滿分 6），內角和六組皆誤辨為內角合，其餘三術語均命中，推論 3.21–5.80 秒。與 INT8_FLOAT16 通過率相同，正式預設及門檻維持不變。此為單一主機合成語音，P0 尚未完成。

2026-11-30：Large-v3 CUDA INT8_FLOAT16 VAD 靜音分段診斷，三種 WinRT 聲線、標準詞級時間戳與批次模式，原始及 held-out 教材各六組；臨時程序覆寫 min_silence_duration_ms=350、speech_pad_ms=200、max_speech_duration_s=30，未注入參考答案（session 60332，chunks 26c530、a2a4b5、ee54f1、d6e336、0a5930，exit 1）。原始教材已觀察到內角和仍誤辨，三聲線標準模式原始對齊均 1/6；原始矩陣完整總計未保留於可見輸出。Held-out 原始及等價品質門檻均 3/6，低於既有 Large-v3 5/6。不採用此調整；正式預設及門檻維持不變。P0 仍未完成。

2026-11-30：Large-v3 CUDA INT8_FLOAT16 通用課堂提示詞診斷，WinRT 三種聲線、標準詞級時間戳及批次，原始及 held-out 教材各六組。僅臨時覆寫 initial_prompt="以下是以繁體中文授課的課堂錄音。講者使用一般學校課程的正式書面用語。"，不含參考答案（session 54712，chunks 23b4b9、b43ec3、c1079d、98752b，exit 1）。原始門檻 3/6（原設定 4/6），等價門檻 0/6，CER 7.81–9.38%、等價 CER 1.59–3.17%，算式 6/6 正確，內角和六組皆未命中，其他三術語均命中，原始推論 4.98–7.73 秒。Held-out 原始及等價門檻均 4/6（原設定 5/6）；Yating、Zhiwei 標準模式 CER 均為 0，但對齊 0/6，批次各為 5/6、6/6，Hanhan 兩模式均通過；推論 4.11–5.53 秒。未採用此調整，正式預設及驗收門檻維持不變。P0 尚未完成。

2026-11-30：Large-v3 CUDA INT8_FLOAT16 獨立 VAD 分段診斷（session 80483，chunks 789a1c、91597d、03c0c5、c1f87e、51eb91、82f91f，exit 1）。以音訊 VAD（1000 ms 靜音、30 秒最長語音、200 ms padding）分段，逐段使用既有標準／批次轉錄及全域時間偏移，未使用參考答案。原始教材原始門檻 6/6（原設定 4/6），等價 0/6，CER 9.38%、等價 3.17%，六組對齊 5/6、算式正確，內角和仍未命中；獨立教材兩套門檻 6/6（原設定 5/6），CER 0–1.37%，對齊 5–6/6，算式及全部術語正確。原始耗時 5.39–9.30 秒，獨立教材 6.02–9.01 秒。新增品質矩陣 CLI --independent-vad 供重現；正式服務預設未改，長影音及自然語音仍待驗收。P0 尚未完成。

2026-11-30：獨立 VAD 診斷與正式轉錄共用 120 秒有界分段函式，ADAPTIVE_DIAGNOSTIC_INDEPENDENT_VAD=1 選用，預設未改。聚焦測試 22/22（chunk 5530cf）；完整 Python 74 項、68 通過、6 略過；npm ci 42 套件、0 vulnerabilities、Tesseract postinstall 警告；Node 36/36、JavaScript 語法與 diff 檢查通過（session 79891，chunk ac744f，exit 0）。長影音真模型資源及退出驗收待完成，P0 尚未完成。

2026-11-30：獨立 VAD 的 Medium CUDA 批次 3600 秒合成音訊首次實測因無效字幕時間碼失敗（session 61533，chunk fcefb5，exit 1）。診斷重現第 111 次模型呼叫，28.648 秒語音區段回傳 28.98 秒零長度尾段（session 68312，chunk 9cd503，exit 1）。修正僅在批次模式已有有效字幕且零長度尾段落在短音訊後、30 秒模型 padding 範圍內時，將文字附於前段而不延長時間碼；超過 30 秒或非零長度無效時間碼仍拒絕。聚焦測試 23/23（session 48548，chunk fe7e2c）。修正後一小時實測 session 65641 因 GPU CIM 查詢超過 15 秒中止（chunk 37e4ca，exit 1），完整時間軸及 GPU 峰值尚未取得；事後 Get-Process 查詢該次兩個 PID 未回傳程序（chunk e3cf1d），完整退出及暫存清理仍待驗收。完整回歸 session 49596（chunks a7844a、357ff4，exit 0）：npm ci 42 套件、audit 0（Tesseract postinstall 提示）、Node 36/36、JS 語法、Python 69 通過及 6 略過、freshness 19/19、diff 檢查通過。P0 尚未完成。

2026-11-30：Windows GPU 資源驗收新增 CIM 取樣逾時及查詢失敗容錯，分開統計失敗次數與有效 GPU counter rows，仍要求至少一筆有效取樣；無資料不計為查詢失敗。專項測試 4/4（chunk 06149f），涵蓋逾時、查詢失敗、無資料、恢復及峰值資料讀取。Medium CUDA 批次獨立 VAD 3600 秒實測 session 9619 執行中（chunk d82c1f）；完整資源與退出證據待取得。P0 尚未完成。

2026-11-30：修正後 Medium CUDA 批次獨立 VAD 3600 秒合成音訊實測 PASS（session 9619），194 cues、最後字幕 3599.988 秒、104,493,653 bytes、wall 645.94 秒、取樣程序樹 CPU 299.92 秒、Working Set 峰值 1940.4 MiB、最多 2 個程序、512 次程序取樣；GPU 170 次取樣、164 次取得 counter rows、2 次查詢錯誤、DedicatedUsage 峰值 1390.86 MiB、SharedUsage 78 MiB、TotalCommitted 1468.86 MiB。程序輸出 PASS 後 session 已終止，CIM 未找到仍執行的轉錄程序。暫存目錄名稱未由本次 smoke 輸出，無法將檔案系統清理結果精確歸屬到本次執行；另發現一個 11/28 建立的舊 `adaptive-whisper-resource-wmgooj2x` 暫存目錄，仍待獨立清理。P0 尚未完成。

2026-11-30：完整回歸 session 48322 exit 0，Python 76 項（70 通過、6 略過）、freshness 19/19、Node 36/36，`npm ci` 安裝 42 套件且 audit 0 vulnerabilities；Tesseract postinstall 顯示警告，未影響安裝及測試結果。`git diff --check` 通過。

2026-11-30：Windows Medium CUDA INT8 批次獨立 VAD 的 120 秒合成音訊實測（session 67108，chunk 6b4b1c，exit 0）。更新 smoke 以保留取樣程序的 Windows 同步 Handle，待程序退出及當次暫存目錄清除後才輸出 PASS。5 cues，末段 119.976 秒，wall 52.86 秒，Working Set 峰值 1614.0 MiB，GPU DedicatedUsage 峰值 1326.86 MiB，19 次 GPU 取樣中 17 次有效、0 查詢錯誤；2 個保留 Handle 的程序均退出，temporary_directory_removed=true。專項測試 6/6（含真實 Windows 子程序及逾時負向測試）。此清理證據僅屬本次 120 秒執行，先前一小時執行的目錄及 11/28 舊目錄仍未獨立驗證。P0 尚未完成。

2026-11-30：Large-v3 CUDA INT8_FLOAT16 獨立 VAD 解碼參數診斷（session 44527，chunks 1f0e88、3c01c2，exit 0 為診斷程序正常結束）。僅 WinRT Hanhan、標準與批次模式，臨時設定 beam_size=5、patience=2.0、length_penalty=0.6、word_timestamps=True，未使用參考答案提示。原始教材兩模式 CER 9.38%、等價 CER 3.17%、原始及等價對齊 5/6、術語 3/4，原始門檻 2/2、等價門檻 0/2，均誤辨內角和。Held-out 兩模式 CER 與等價 CER 均 0、對齊 6/6、術語 4/4，兩套門檻均 2/2。與既有獨立 VAD 基線相比，未解決原始教材術語問題；不採用參數調整，正式預設及門檻維持不變。P0 尚未完成。

2026-11-30：Windows Medium CUDA INT8 批次獨立 VAD 3600 秒合成中文 M4A 完整重驗（session 74557，chunk 0f600d，exit 0，PASS）。194 cues，末段 3599.988 秒，104493653 bytes，wall 526.89 秒，程序樹 CPU 283.38 秒，Working Set 取樣峰值 1871.0 MiB，最多 2 程序，648 次取樣；GPU 190 次取樣、187 次有效、1 次查詢錯誤，DedicatedUsage 峰值 1390.86 MiB、SharedUsage 78 MiB、TotalCommitted 1468.86 MiB。兩個取樣程序均確認退出，temporary_directory_removed=true。一小時獨立 VAD 退出及本次暫存清理門檻達成；11/28 舊目錄仍待獨立清理，原始教材品質、自然人聲及跨硬體驗收仍未完成。


2026-11-30：Large-v2 CUDA INT8_FLOAT16 獨立 VAD，WinRT Hanhan、Yating、Zhiwei 三聲線各標準詞級時間戳及批次模式。原始教材（session 96716，chunks f99a0e、3929d1，exit 0）原始及等價門檻均 6/6，CER 6.25%、等價 CER 0%，原始對齊每組 5/6、等價對齊 6/6，六組均命中四術語（含內角和）及兩算式，推論 8.95–14.63 秒。Held-out（session 7110，chunk 6aa7a2，exit 0）原始及等價門檻均 6/6，六組 CER 與等價 CER 均 0、對齊與涵蓋均 6/6、四術語及兩算式均正確，推論 8.74–14.91 秒。皆為預設語速無噪音合成語音，正式模型預設未變；噪音、快速語音、自然人聲及跨硬體仍需驗收。


2026-11-30：Large-v2 CUDA INT8_FLOAT16 獨立 VAD 原始 SAPI Hanhan Desktop 矩陣（session 78300，chunk d9dfa7，exit 0），正常語速無噪音、快速 rate=3、慢速 rate=-2 加 15 dB SNR 噪音，三條件各標準詞級時間戳及批次。原始及等價門檻均 6/6，所有 CER 6.25%、等價 CER 0%、原始對齊 5/6、等價對齊與涵蓋 6/6、四術語及兩算式正確；推論 6.83–17.99 秒。已覆蓋原始合成語音矩陣，正式預設未改，仍須自然人聲及跨硬體驗收。

2026-11-30：Linux CPU Small 批次正式 HTTP 轉錄單執行緒重驗，commit `cea221e52315c21ce800bde2f0b9d32346ffabdf`，[Actions run 46454486700](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46454486700)，job 141973611151，成功。3600 秒合成 M4A（91,535,719 bytes），295 cues，末段 3599.92 秒，wall 395.94 秒，CPU 395.296217 秒，memory.peak 1,277,837,312 bytes，pids.events max=0，memory.events 各項均為 0（含 oom、oom_kill），worker cgroup cleanup confirmed。Workflow 明確設定單執行緒旗標，與正式預設行為相同；未設定旗標的分支已有單元測試，未另做實機重跑。不同 runner 與字幕數量不支持速度或辨識品質的因果結論。P0 仍待代表性自然人聲、跨硬體及其餘驗收。

2026-12-01：Windows Chrome 158.0.8127.89 大型掃描 PDF 壓力測試（`.venv/Scripts/python.exe -u tools/browser_large_pdf_smoke.py --rounds 100`，session 15102，chunks 7b1b9d、8a0b0c、059a70）100/100 輪連續完成，共 2,000 頁，每份 3,153,518 bytes；逐頁非空、頁序、儲存、每輪 Worker 清理及無外部請求檢查通過，PASS、Browser closed、exit 0。100 輪耗時加總 2162.30 秒；活動取樣多程序 Private Bytes／Working Set 峰值 1285.79／1052.39 MiB。GC 後總 Private Bytes 首末 10 輪平均 916.47→948.59 MiB，renderer 平均 102.64→193.50 MiB，首末輪 renderer 106.67→197.92 MiB，GPU 673.88→669.97 MiB；末輪總 Private Bytes 958.68 MiB。早期另有暫時性的 on_device_model 程序，故總量不能單獨用來判斷 renderer 趨勢。全部 8 個取樣 OS PID（3168、19764、23540、30120、33308、41844、57284、69456）事後查詢均無存活程序。此證據支持有限輪數功能及退出清理，renderer 持續增量尚未定位，不能據此判定長期記憶體穩定。P0 尚未完成。

2026-12-01：Chrome 大型掃描 PDF 不儲存教材對照（session 73624，chunks cdd35a、919272、92797c，exit 0），同一 20 頁合成 fixture 連續 10 輪共 200 頁；每輪確認 20 個頁碼標記、清除檔案選擇、無存活 Worker target，教材版本始終 1。GC 後全部 renderer Private Bytes 合計 105.46→109.91 MiB，其中取樣第二項 59.16→68.00 MiB；頁面 JS heap 4.228→4.421 MiB、DOM nodes 626→626（第 8 輪 627）、documents 1→1、事件監聽器 40→40。Browser closed 正常返回；本次未記錄 Chrome 版本或 OS PID 退出複核，也未執行外部請求檢查。此對照顯示即使無版本累積仍有 renderer 增量；未配對同輪數的儲存組且程序未按 PID 配對，不可定量歸因，長期穩定性仍待確認。

2026-12-01：Chrome 158.0.8127.89 大型掃描 PDF 配對對照（session 9951，chunks fabc80、19410f、62e99c、33d1db、380996，exit 0），兩組各獨立啟動瀏覽器、各 10 輪共 400 頁，使用同一合成 fixture；每輪頁碼標記數、Worker target 清理及無外部請求均通過，儲存組每輪確認來源名稱。未儲存組 renderer PID 16140 的 GC 後 Private Bytes 58.88→65.18 MiB（+6.30），JS heap 4.224→4.417 MiB，DOM 626→626，版本固定 1；儲存組 renderer PID 37332 為 62.62→70.50 MiB（+7.88），JS heap 4.224→4.432 MiB，DOM 632→686，版本 2→11。兩組事件監聽器固定 40；全部 renderer 合計分別 109.41→110.50、110.63→113.31 MiB。兩組 Browser closed，六個取樣 renderer PID 事後 Get-Process 均無回傳。儲存組 DOM 隨版本增加，但兩組主要 renderer 增量接近，版本歷程不足以單獨解釋增量；單次配對、有限輪數及程序角色未精確辨識，不能確認因果或長期穩定。

2026-12-01: OCR initialization regression: injecting HTTP 404 for chi_tra.traineddata.gz now rejects the recognition promise, terminates the worker (zero CDP worker targets), and produces zero uncaught page errors. Removing the interception allows a subsequent recognition to return nonempty content, again with zero workers and page errors (Chrome, chunk aa48cc, exit 0). The synthetic canvas text was not a valid accuracy fixture. Node 36/36 and vendor syntax check passed (chunk 8fd79a). Initialization timeout/abort and long-duration memory stability remain open. The Tesseract 7.0.0 vendored bundle patch replaces the swallowed initialization catch with worker termination and rejection of workerRes; native worker errors also terminate the worker. Keep these changes when updating the vendor bundle.

2026-12-01: Persistent Chrome regression: `.venv/Scripts/python.exe -u tools/browser_ocr_init_failure_smoke.py` passed on Chrome 158.0.8127.89 (chunk f05d34, exit 0). An injected HTTP 404 rejects OCR initialization, leaves zero workers and page errors, and removing the interception permits correct recognition of the synthetic Chinese marker.

2026-12-01: Chrome 158.0.8127.89 initialization fault regression passed (chunk 829025, exit 0). With the language response stalled, cancellation returned AbortError in 1004.2 ms and a configured 1500 ms deadline rejected in 1502.4 ms; zero worker targets and zero page errors after each case. HTTP 404 and correct synthetic Chinese marker recovery also passed. Application initialization deadline is 60000 ms; the shorter test deadline exercises the same vendor path. Long-duration memory stability remains open.

2026-12-01: Chrome synthetic OCR worker reuse comparison (session 11409, chunks d3bfd9, 8bf951, 6804ab, 022e15; exit 0). Two independently launched browsers each performed 30 nonempty recognitions on the same 1555 x 2200 canvas image in three batches of ten. With a fresh worker per image, the sampled renderer PID 51992 private memory after GC was 33.71, 45.80, 46.29, 47.19 MiB (baseline and three batches); with one worker per ten images, PID 41872 was 28.57, 38.35, 135.17, 135.07 MiB. Page JS heap ended at 1.94 and 1.90 MiB respectively, DOM nodes at 463 in both arms. Each batch reached zero worker targets within 137 ms; both browser.close calls returned. An earlier immediate worker-count assertion failed (5fb7e6); the successful comparison allows up to ten seconds for asynchronous CDP target destruction. Reuse did not improve sampled memory in this single paired run, so retain the existing per-image lifecycle. This direct vendor experiment checks nonempty output, not accuracy or application cancellation; browser version, external requests, peak memory and OS PID exit were not checked. Long-duration memory stability and root cause remain open.

2026-12-01: Chrome 158.0.8127.89 isolation diagnostics using the actual recognizeImage implementation. Five separate top-level pages in a single browser context, five nonempty recognitions per page (session 78400; chunks ff30ad, c4fcfb, 88881d; exit 0). Persistent renderer PIDs 16204 and 23788 sampled after page close/GC changed 27.87 to 27.82 MiB and 32.35 to 32.45 MiB; the other sampled renderer PID changed each batch. In a separate browser, five same-origin hidden iframes with five nonempty recognitions each (session 73777; chunks 40ff47, 3387c1; exit 0) shared the persistent renderer set; PID 52060 grew 28.08 to 45.00 MiB. Both experiments reached zero worker targets after each batch and browser.close returned. Same-origin iframe removal did not reproduce top-level page isolation. Neither run measured peak memory, checked OS PID exit independently, external requests, accuracy, or cancellation; the experiments do not establish long-duration stability. Avoid adding an iframe or popup lifecycle to the application based on this evidence.

2026-12-01: Chrome 158.0.8127.89 image-message transfer comparison (session 54052; chunks dc0cbf, cb9103, a46835; exit 0). Two independent browsers each performed 30 actual recognizeImage calls in batches of ten using the same 1555 x 2200 synthetic canvas. Structured clone renderer PID 28908 private memory after GC was 31.41, 42.92, 44.10, 44.72 MiB; transferable Uint8Array buffer renderer PID 56328 was 28.41, 40.17, 41.54, 42.59 MiB. All 60 recognitions matched the Chinese marker, every batch ended with zero worker targets, no external page requests were observed after navigation, and the treatment intercepted exactly 30 recognition messages. The 13.31 versus 14.18 MiB increases provide no evidence of improved retained memory from transferring the buffer. Retain the production message path. This single paired synthetic run did not measure peak memory, independently verify OS PID exit, or exercise cancellation. Long-duration stability remains open.

2026-12-01: ARM64 Linux CPU Small batched HTTP acceptance, commit 27a48a4a0a6781dd5a8069e014056bb7a620f66d, Actions run 46654093550 / job 142665767716: architecture and binary dependency installation succeeded; 3600-second synthetic transcription hit HTTP 504 at the existing 1800-second worker deadline (elapsed 1804.87 s, worker CPU 1799.433152 s, peak memory 1407537152 bytes, PID max events 0, all memory events 0, worker cgroup cleanup confirmed, exit 1). No full transcription or quality acceptance. The resource limits remain unchanged. ARM64 throughput remains open.

2026-12-01: ARM64 PID diagnostic run 46667408918 (job 142713049640) exited 1 before transcription: strace: Stack traces (-k/--stack-trace option) are not supported by this build of strace. Worker cgroup cleanup confirmed by shell, but no worker launched or transcription measured. Stack tracing is now conditional; retry pending.

2026-12-01: ARM64 two-thread PID diagnostic retry, commit d1f65993649bae081356b7cd74d2fce52b53537c, [Actions run 46667740621](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46667740621), job 142714243413, success. Synthetic 60-second M4A (1524902 bytes), 5 cues, final cue 60.0 s, wall 31.69 s, worker CPU 69.790274 s, peak memory 1035632640 bytes, pids.events max=210, 210 EAGAIN clone3 failures, no OOM events, worker cgroup cleanup confirmed. The ARM64 strace build cannot capture native stacks, so the internal thread-pool source remains unverified. This diagnostic does not satisfy the one-hour throughput or representative speech gates. Production limits and default unchanged.

2026-12-01: ARM64 two-CPU affinity diagnostic, commit 5b9b20b235ca009481739865da87dca2df003d50, [Actions run 46669548549](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46669548549), job 142720700754, success. Requested CPUs 0,1, two inference threads, synthetic 60-second M4A (1524902 bytes), 5 cues, final cue 60.0 s, wall 56.10 s, worker CPU 80.841011 s, peak memory 1035014144 bytes, 306 PID-limit events and 306 EAGAIN clone3 failures; worker cgroup cleanup confirmed. Earlier unrestricted run 46667740621 took 31.69 s with 210 events. Single-run comparison on separate hosted runners does not isolate affinity as the cause, and worker affinity itself was not independently sampled. Do not adopt as production mitigation; one-hour ARM64 throughput remains open.

2026-12-01: ARM64 same-runner CPU Small compute comparison, commit 474d6864ee80b1c9f95bdc5bf0f46db2bc91d4e3, [Actions run 46671209556](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46671209556), job 142726623862, success (status chunk 07b1a1, logs f44e63 and 312e4d, exit 0). CTranslate2 4.9.1 reported float32, int8, int8_float32 support. Two sequential one-thread jobs used identical synthetic 60-second M4A (1524902 bytes) and existing limits. INT8: 43.73 s wall, 43.600000 s worker CPU, 949567488 bytes peak memory, 5 cues, final cue 60.0 s. FP32: 77.44 s wall, 77.287815 s worker CPU, 1729146880 bytes peak memory, 15 cues, final cue 59.98 s. Both had PID max 0, all memory events 0 and verified worker cgroup cleanup after each job. The single comparison supports retaining INT8 for throughput and memory; the cue-count difference is not a transcription accuracy measurement. One-hour ARM64 throughput and representative quality remain open.

2026-12-01: ARM64 same-runner CPU Small INT8 batch-size comparison, commit 9328909197695ce101cd26391e0bd2b6fe038fd9, [Actions run 46673347576](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46673347576), job 142734336461, success (status chunk 05491f, log chunk 755499, exit 0). Two sequential single-thread jobs used 120-second synthetic M4A (3045220 bytes each) and existing resource limits. Batch 2: 77.43 s wall, 77.271172 s worker CPU, 1302618112 bytes peak memory. Batch 4: 73.11 s wall, 72.939265 s worker CPU, 2079633408 bytes peak memory. Both returned 8 cues ending at 119.68 s, PID max events 0, all memory events 0 and worker cgroup cleanup after each job. Batch 4 reduced wall time by approximately 5.6% while increasing peak memory by approximately 59.6%. Retain production batch 2; actual clip grouping was not independently measured, and this single paired short test cannot establish representative quality or one-hour ARM64 throughput.

2026-12-02: ARM64 single-thread CPU Small INT8 batch-2 phase profiling, commit 33880b27d826a0e4544abe4c14af55722ce7304a, [Actions run 46769621961](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46769621961), job 143079413125, success (status chunk 71dbd3, log chunks 10e611 and 5b7e3d, exit 0). The synthetic 600-second M4A (15222938 bytes) returned 39 cues ending at 599.96 s, wall 377.86 s, worker CPU 377.544313 s, peak memory 1401524224 bytes, PID max events 0, all memory events 0 and worker cgroup cleanup confirmed. Selected cProfile results in seconds (own/cumulative): add_word_timestamps 0.012/83.462, generate_segment_batched 68.973/75.011, encode 68.621/68.621, find_alignment 26.078/26.134, feature extractor __call__ 0.097/0.205, decode_bounded 0.028/0.359. Profile total 385.698 s differs from HTTP wall time; selected cumulative boundaries overlap and do not account for all native or worker time. Profiling overhead is not independently measured. The visible model generation, encoding and alignment costs warrant targeted investigation. This run does not establish one-hour throughput or representative speech quality; production configuration and limits remain unchanged.

2026-12-01: Chrome 158.0.8127.89 memory-infra diagnostic (session 51119, chunk b22e75, exit 0) performed 30 real recognizeImage calls using a 1555 x 2200 synthetic canvas, three batches of ten, with nonempty results and zero worker targets after each batch. GC-following Windows private memory for renderer PID 11696 was 30.57, 40.96, 42.15 and 43.37 MiB; total sampled browser private memory was 301.91, 520.58, 664.49 and 665.24 MiB. GPU private memory after batches was 332.89, 471.62 and 471.34 MiB. Detailed memory dumps were captured, but a global-only event overwrote the principal renderer allocator roots in the diagnostic aggregation. The other two renderer samples showed small malloc effective-size increases, with partition_alloc and V8 root effective sizes unchanged. These root values are allocator accounting and cannot be equated to OS private bytes. The diagnostic does not establish the cause of retained memory, long-duration stability or independent OS PID exit; the GPU plateau is limited to this short observation. Production behavior unchanged.

2026-12-01: Corrected memory-infra diagnostic aggregation merges non-global allocator roots by PID instead of overwriting them with global-only events. Chrome 158.0.8127.89, session 63914, chunks b5729c and f06222, exit 0. Thirty actual recognizeImage calls on a 1555 x 2200 synthetic canvas, three batches of ten, nonempty results, zero worker targets after each batch and no external page requests after navigation. Main renderer PID 19080 GC-following CC effective-size accounting (MiB): 7.500, 135.501, 266.002, 396.502; GPU root 19.312, 45.187, 45.187, 45.187; malloc 13.785, 22.916, 23.835, 23.816; V8 2.360, 2.865, 2.865, 2.865. Renderer OS private memory 31.52, 41.99, 43.02, 43.86 MiB; GPU process OS private memory 151.96, 318.86, 468.90, 468.93 MiB. Browser total OS private memory 306.54, 504.75, 658.11, 660.39 MiB. CC accounting is not equivalent to committed OS memory; the roughly linear CC increase warrants targeted suballocation and Canvas rendering comparisons. Browser close returned, independent OS PID exit and accuracy were not checked. No production change or proof of a memory leak; long-duration stability remains open.

2026-12-01: Chrome 158.0.8127.89 paired synthetic diagnostic, session 16036, chunks a51eb7, a0c988, 3c84a0, exit 0. Thirty actual recognizeImage calls per arm, same 1555 x 2200 canvas, three batches of ten; each arm recognized the Chinese marker 30/30 with zero worker targets after each batch and no external page requests after navigation. Default Canvas CC effective-size accounting (MiB) 7.5, 135.501, 266.002, 396.502; treatment with willReadFrequently true 7.5, 5, 5, 5. Default GPU process private memory 151.52, 317.84, 454.24, 454.38; treatment 151.41, 148.95, 148.95, 148.96. Total browser private memory 309.81 to 647.85 versus 308.60 to 340.76 MiB; renderer private memory 33.77 to 45.86 versus 31.87 to 43.75. Default image-cache GPU suballocation accounted for 391.502 MiB at the end; no image-memory subtree reported for treatment. This single paired run supports the OCR downsampling option but does not establish long-duration stability, independent OS PID exit, or peak resource use. Production OCR downsampling now requests willReadFrequently true, with context options asserted by the existing asynchronous encoding cleanup regression. Node 36/36, OCR focused 6/6, JS syntax, npm ci (audit zero vulnerabilities), Python tests directory 19/19 and diff check passed (4a8343, 0db21e); project venv tools discovery 78 tests, 6 skipped, exit 0 (6026cf). Chrome initialization abort 1005 ms, timeout 1502.1 ms, HTTP 404 recovery marker, zero workers and page errors passed (96e891, 6026cf). Full 100-round PDF stress was subsequently completed. See the next entry.

2026-12-01: Windows Chrome 158.0.8127.89 after the OCR CPU Canvas change (7f5a464), session 65630, terminal chunk 541207 exit 0, log audit chunks 29ad0d and a69279 exit 0. All 100 sequential rounds passed, 2,000 synthetic PDF pages, 3,153,518 bytes per document, with per-round nonempty page results, page order, save, zero workers and no external page requests. Total round duration 1732.44 s; sampled peak private/working set 1281.15/977.16 MiB. Post-GC total private first/last ten-round mean 843.76/938.38 MiB; main renderer 60.46/146.83 MiB; GPU 651.77/658.40 MiB. Main renderer first/last round 56.34/152.64 MiB, GPU 657.45/653.40 MiB. Terminal log reports PASS and Browser closed. Seven unique post-GC sampled browser PIDs checked independently: 2068, 4916, 6548, 18776, 21788, 43308 and 71544. Six were absent; PID 71544 was reused by pwsh (start 23:58:07 local time after the browser run), so no sampled browser identity remained. This is post-GC PID coverage, not an exhaustive process-tree inventory. Compared with the prior 100-round run, working-set peak and elapsed time were lower in this single repeat; the main renderer still grows and GPU/total process memory is not directly attributable to the change from this comparison alone. Long-duration memory stability remains open.

2026-12-02: Isolated PDF render/PNG encode paired diagnostic, 10 rounds of 20 pages per arm (400 pages total), same synthetic PDF and fresh Chrome instance per arm. Default vs willReadFrequently: total elapsed 13.95/19.05 s including baseline sample; post-GC total private memory 267.48 to 806.05 / 259.68 to 804.38 MiB; main renderer 33.41 to 45.47 / 33.62 to 46.47 MiB; GPU 120.16 to 641.85 / 113.43 to 640.40 MiB. Both arms returned 20 nonempty PNGs per round and identical aggregate encoded size (1888246 bytes); this does not establish byte-for-byte image equality. Initial diagnostic stopped after three rounds because the immediate worker-target assertion failed (53a73e). Revised diagnostic waits at most five seconds for zero worker targets, and checks no external page requests; both arms completed (PASS log, 11db62) and independent lookup found none of the 14 sampled PIDs (53b07b). These are post-GC observations, not activity peaks. No OCR inference was performed. This single paired result does not support changing the PDF rendering Canvas option, unlike the earlier OCR downsampling result. Remaining long-duration renderer growth is unresolved.

2026-12-02: ARM64 beam comparison diagnostic is opt-in. The same runner compares beam sizes 5 and 3 with 120-second synthetic HTTP transcriptions, single inference thread, existing limits and per-job cgroup cleanup. Focused Python tests (23/23) and Bash syntax check passed (chunk 7322d7, exit 0). Actual performance and representative recognition quality remain unverified.

2026-12-02: ARM64 CPU Small INT8 batch-2 single-thread beam comparison, commit 4f95d00abbe2e1f591b27a8e17abdf4d4f771ca0, [Actions run 46773824991](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46773824991), job 143093971384, success (status chunk ae3d80, logs 56c746 and 147a77, exit 0). Both jobs used synthetic 120-second M4A (3045220 bytes). Beam 5: wall 75.57 s, worker CPU 75.144753 s, peak memory 1309974528 bytes, 8 cues ending 119.68 s. Beam 3: wall 42.85 s, worker CPU 42.707795 s, peak memory 1135153152 bytes, 5 cues ending 120.0 s. Both had PID max events 0, all memory events 0 and worker cgroup cleanup after each job. Beam 3 reduced wall time by 43.3% and peak memory by 13.3%. Cue count differs; transcript accuracy was not measured, and this short synthetic comparison does not satisfy the one-hour throughput or representative quality gates. Retain the existing production default pending quality evidence.

2026-12-02: Windows CPU Small INT8 batch-2 single-thread direct synthetic teaching-quality comparison using the existing quality matrix, SAPI Hanhan, baseline and held-out fixtures, normal/fast/15 dB noise conditions (noise fixture slow rate -2), one reused model and the opt-in beam 5/3 setting. Session 67594, chunks df14c8, 90f8ac, 3497c0, 268516, 9cf3c2, 2dcf9c and terminal 14c6bc, exit 0 (diagnostic process completion). Each pair used identical audio SHA-256; all 12 arithmetic checks passed. The following values are beam 5/3 respectively:

| Fixture / condition | Inference seconds | Raw CER | Equivalent CER | Raw aligned / total (beam 5, beam 3) | Equivalent aligned / total (beam 5, beam 3) | Term hits |
| --- | --- | --- | --- | --- | --- | --- |
| Baseline normal | 33.10/31.25 | 10.94%/10.94% | 3.17%/3.17% | 4/6, 4/6 | 5/6, 5/6 | 3/4, 3/4 |
| Baseline fast | 35.51/35.72 | 10.94%/12.50% | 3.17%/6.35% | 4/5, 4/4 | Not retained in evidence record | 3/4, 2/4 |
| Baseline noise | 34.99/32.25 | 12.50%/12.50% | 6.35%/6.35% | 4/4, 4/4 | Not retained in evidence record | 2/4, 2/4 |
| Held-out normal | 32.43/32.75 | 1.37%/2.74% | 1.37%/2.74% | 5/5, 4/4 | Not retained in evidence record | 3/4, 3/4 |
| Held-out fast | 33.32/31.47 | 1.37%/1.37% | 1.37%/1.37% | 5/5, 5/5 | 5/5, 5/5 | 3/4, 3/4 |
| Held-out noise | 33.93/33.31 | 4.11%/4.11% | 4.11%/4.11% | 4/4, 4/4 | 4/4, 4/4 | 2/4, 2/4 |

Beam 5 raw gate 2/6 (held-out normal and fast), beam 3 raw gate 1/6 (held-out fast); equivalent gate 0/6 for both. Total inference time 203.28/196.75 s (3.2% lower for beam 3). Baseline fast lost an additional term (攝氏) and held-out normal lost one aligned phrase; 潮汐 was missed in every held-out condition. Keep production beam 5. This Windows direct synthetic inference diagnostic does not establish ARM64 recognition quality, natural-voice teaching-material accuracy, bounded HTTP worker behavior or one-hour throughput. P0 remains open.


2026-12-02: Paired 20-page synthetic scanned PDF memory-infra diagnostic, three rounds per fresh Chrome instance (session 58101, chunks 04ff3e, 7ea38d, 0ab756). Both render/PNG-only and production parseMaterialFile OCR paths completed 60 pages; OCR returned 20 page markers and 328 non-marker characters per round. All six rounds had zero worker targets within five seconds and zero observed external page requests. Post-GC Windows CDP-sampled private memory (MiB), baseline and rounds 1–3: render 277.62, 822.24, 845.75, 852.99; OCR 258.65, 858.33, 875.30, 885.07. GPU process private memory: render 128.47, 630.65, 645.56, 646.83; OCR 111.35, 629.49, 643.77, 644.26. Main renderer private memory: render 29.57, 42.61, 45.82, 45.84; OCR 29.33, 52.60, 49.85, 50.19. Summed page-processing wall time was 10.30/89.34 s, excluding dumps and setup. Render trace contained 782985600 bytes of main-renderer CC image-cache accounting at the final observed dump; this is not OS committed memory. OCR first post-round detailed dump reported success=false; subsequent two reported success=true, but Tracing.tracingComplete was not observed within the 30-second deadline and the overall process exited 1 (AssertionError: trace incomplete). Render browser close returned; OCR close ran in finally. A later independent PID lookup returned no data for the 17 sampled IDs (chunk 13a807, exit 1), insufficient to prove full process-tree exit. This suggests shared PDF rendering contributes substantially to GPU retention; it does not establish OCR allocator attribution, exact text accuracy, or long-duration stability. Production behavior unchanged; P0 remains open.

2026-12-02: Full OCR memory-infra diagnostic rerun using CDP ReturnAsStream (session 87306, chunks 528a1e and b99ee8, exit 0). Three 20-page rounds returned 20 markers and 328 non-marker characters each, with zero worker targets and observed external requests. All four detailed dumps succeeded. Post-GC private memory (MiB), baseline and rounds 1–3: total 231.64/849.12/880.94/899.53; GPU 81.49/623.85/637.29/637.77; main renderer 32.00/56.06/58.66/60.55. Main renderer CC image-cache accounting (bytes) absent/260995200/508940640/769935840; GPU transfer-cache accounting absent/260996224/260995200/260995200. Processing wall time totaled 52.46 s excluding setup and dumps. Browser close returned; subsequent lookup of all eight sampled PIDs reported absent (chunk b1ea76, exit 0). This supports PDF rendering cache as a major contributor, but allocator accounting differs from OS private memory and does not establish exact OCR accuracy or long-duration stability. P0 remains open.

2026-12-02: Chrome 158.0.8127.89 paired PDF render/PNG-only diagnostic, session 25546 (chunks 4ee651, f3ee2a, f05a11, aab1db, 8ce946; exit 0). Same synthetic 20-page fixture, three rounds per fresh browser, default versus isOffscreenCanvasSupported:false plus isImageDecoderSupported:false. All rounds rendered 20 PNGs, with zero worker targets within five seconds and zero observed external page requests. Post-GC total private MiB baseline and rounds 1–3: default 198.40/782.21/802.57/804.36; treatment 201.12/646.68/646.36/646.68. GPU private MiB: default 70.82/626.32/644.87/645.30; treatment 72.13/472.57/473.59/473.60. Main renderer private MiB: default 25.38/41.97/43.29/44.48; treatment 26.21/49.36/47.93/48.23. Summed round time 6.51 versus 25.75 s. Combined SHA-256 of ordered per-page PNG hashes was constant within each arm but differed across arms (default 301530eb580904746c1cb5682dc7c5bbac6cb792930ca3d4e92260a684bc72b9; treatment e13379b0bd4e5739d36e02a50519dcd4f119373402b50a8bce1fc8a9158457f3). Both browser close calls returned. These combined settings reduce GPU retention but increase latency and change rendered PNG encoding or pixels; OCR accuracy and individual option effects were not measured. Production defaults retained; P0 remains open. Subsequent lookup found all 14 sampled PIDs absent.

2026-12-02: Chrome 158.0.8127.89 three-arm PDF render plus local recognizeImage diagnostic, session 33947, chunks 75474a, 3e8f4f, 8ab052, b77f4c, 04154c, f9a6ce, ff0288 (exit 0). Identical 20-page synthetic fixture; two rounds per fresh browser; default, isOffscreenCanvasSupported:false alone, isImageDecoderSupported:false alone. All six rounds returned 20/20 exactly matching page texts after whitespace normalization, 151 characters per round and identical ordered normalized-text SHA-256 15f09eae0937c84e458c29a2260f58eafbc6a1bec5c38fabb94e939c9a7d6381. Zero worker targets within five seconds and zero observed external page requests in all rounds. Post-GC total private MiB baseline/round 1/round 2: default 204.23/818.31/831.70; offscreen 204.27/782.79/793.51; decoder 208.27/555.05/581.78. GPU private MiB: default 72.40/623.25/638.61; offscreen 71.52/590.38/604.19; decoder 75.30/318.68/351.48. Aggregate renderer private MiB: default 76.10/103.26/100.98; offscreen 76.47/103.67/99.85; decoder 77.00/147.29/143.76. Summed round wall seconds 39.12/34.22/59.01; measured render/PNG/hash/page-cleanup seconds 4.80/4.45/29.38. Default and offscreen PNG digests match prior default; decoder-only matches prior combined-treatment digest. All browser close calls returned. Decoder option explains the PNG hash difference and larger GPU reduction in this fixture, while increasing renderer memory and latency; this is a diagnostic using direct PDF.js rendering and production OCR, not the normal import entry point. No natural or varied document quality, long-run stability, or cross-browser performance conclusion. Keep production defaults; P0 remains open. Subsequent process search matched 0 of 21 sampled PIDs.

2026-12-02: Chrome 158.0.8127.89 varied synthetic scanned-PDF paired diagnostic, session 61411 (chunks 12ff06, f11ac7, 94d470; exit 0). Identical 12-page RGB JPEG-in-PDF fixture SHA-256 d496d5586043c380b537fcfc9a29277f6791c7d50965951cfdaa9b4b825ba861; alternating portrait/landscape, three Traditional Chinese teaching lines per page, varied font sizes and light background. Each fresh browser ran direct PDF.js rendering plus production recognizeImage once, with default or isImageDecoderSupported:false. Both arms returned 12 nonempty texts, 10/12 exact normalized pages, edit errors [0,0,0,0,4,0,5,0,0,0,0,0] over 315 reference characters, CER 2.857%. Normalized-text SHA-256 differed (default 2454dbd8ecf03716c333289d26e593d409c0075ae7b94ca6ead730672c27ba2f; decoder-off a4e6d09b6e01c1010a3baebfe1f22e5bbf6f8eed2d7b0223e32274081d5bf4ed), so identical aggregate accuracy does not establish identical output. Baseline/final private MiB: total 218.53/577.68 vs 208.16/508.20; GPU 84.98/394.40 vs 75.16/282.80; aggregate renderer 77.04/101.21 vs 76.26/143.86. Elapsed 9.18 vs 13.90 s; zero worker targets within five seconds and zero observed external page requests, both browser close calls returned. This is a one-round synthetic diagnostic, not representative original material or long-run evidence. Keep production defaults; P0 remains open. Subsequent process search matched 0 of 14 sampled PIDs.


2026-12-02: Windows active OCR close smoke extended to --engine chromium/firefox/webkit (default chromium). Session 39793, chunks 7fbae3 and 2ad610, exit 0; real local Tesseract recognition was started and still unsettled immediately before closing. Chrome 158.0.8127.89 (one active CDP worker), Firefox 159.0, WebKit 27.2: respectively 8/7/7 live sampled process handles, all signaled after close; combined close-and-exit 0.592/2.016/0.331 seconds. Uses retained Windows process identities, synthetic images, and a single run per engine. This establishes sampled process exit only, not exhaustive descendant enumeration, forced OS termination, or long-run stability. Production OCR unchanged; P0 remains open.

2026-12-02: The opt-in ARM64 thread-count comparison uses two sequential 60-second synthetic HTTP jobs with one and two CPU inference threads, existing cgroup limits and per-job cleanup checks. Linux /proc/self/status is sampled around decoding, model construction, VAD, transcription and first segment generation. Snapshots may miss transient thread creation; pids.events remains necessary. Focused transcription regression passed 23/23 (chunk a72d89). Actual ARM64 comparison and one-hour throughput remain open.


2026-12-02: ARM64 CPU Small INT8 batch-2 thread-count comparison, commit 673887eb5774bd2238f7e8a3ffb6ab31d80bc1e4, [Actions run 46877188956](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46877188956), job 143446357281, success (log retrieval chunk d19bdf, exit 0). Two sequential jobs used synthetic 60-second M4A (1524902 bytes), one/two inference threads. Wall 42.99/24.19 s; worker CPU 42.828210/55.055360 s; peak memory 948379648/1035264000 bytes; PID max events 0/181. Both returned 5 cues ending at 60.0 s, all memory events zero, and per-job worker cgroup cleanup. Thread snapshots (before decode, after decode, after model, after VAD, after transcribe, first segment, after render) were 1/2/2/3/3/4/4 and 1/1/3/4/4/7/8 respectively. The additional persistent threads appear mainly during model construction and segment generation; snapshots cannot attribute transient clone attempts to a native library. The 43.7% wall-time reduction does not justify the observed PID-limit violations. Retain the existing production configuration and caps; one-hour throughput and representative quality remain open.

2026-12-02: The CTranslate2 v4.9.1 ARM64 wheel build script enables OpenMP, OpenBLAS and Ruy; its CPU backend source selects Ruy for INT8 and OpenBLAS for FP32. Enable CT2_VERBOSE=1 only in the opt-in thread-count diagnostic to capture the installed wheel runtime backend and ISA. Actions run 46879964222 (job 143456091961, commit 05ff147, success) confirmed NEON, OpenBLAS SGEMM, Ruy GEMM_S8, and selected compute type int8_float32 in both arms. One/two threads: wall 42.63/23.77 s, peak memory 948908032/1036869632 bytes, PID-limit events 0/197. Both yielded 5 cues ending at 60.0 s and cleaned up the worker cgroup. Native clone attribution and one-hour throughput remain open; production configuration and limits are unchanged.

2026-12-02: ARM64 PID diagnostic can build a stack-enabled strace from the runner signed Ubuntu source archive when the installed tracer lacks -k. Explicit diagnostic tracer is checked before use. Local npm tests (36/36), JavaScript syntax, workflow YAML parsing, Bash syntax (three workflow scripts), and git diff --check passed. Native stack capture and one-hour throughput remain pending.
