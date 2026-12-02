# 自適應自修系統路線圖

> 本檔為待辦與里程碑的單一來源。詳細測試、修復及歷史證據見 [驗收紀錄](docs/ACCEPTANCE.md)、[安全文件](SECURITY.md)、[審查紀錄](REVIEW.md) 與 Git 歷史。

## 現況與已完成里程碑（2026-12-03）

| 日期 | 已完成事項 |
| --- | --- |
| 11/22–23 | 單機學習原型、家人 × 科目邏輯隔離、練習與複習、備份還原、教材版本與 SHA-256；IndexedDB v1→v2 升級回歸。 |
| 11/22–23 | TXT/Markdown/CSV、PDF、DOCX、PNG/JPEG/WebP OCR、掃描 PDF（最多 20 個影像頁）、人工校對與跨人跨科取消。Chromium 合成資料 E2E 通過。 |
| 11/23 | SRT/VTT 匯入、本機 Whisper CLI、網頁一鍵轉錄與人工確認；短合成中文音訊真模型網頁 E2E 通過。 |
| 11/24–25 | HTTP 任務取消、逾時與工作槽清理；真 Whisper 三輪取消、受控異常退出與服務關閉測試通過；最長 180 秒合成音訊真模型 smoke 通過。 |
| 11/25–26 | Windows Job Object 程序樹清理及資源限制（4 GiB、8 程序、14400 秒 user CPU）；POSIX 獨立程序群組清理；1800 秒 wall-clock 逾時。 |
| 11/29 | Linux delegated cgroup v2 整組資源治理與清理在 Ubuntu CI 完成五項實機整合測試，涵蓋核心記憶體／程序限制、累計 CPU watchdog、`setsid` 後代清理及宿主退出後獨立 watchdog 清理。 |
| 11/26–27 | 實際音訊樣本上限 60 分鐘、SRT 字元及位元組限制；五種影音格式解碼、多音軌選擇、3600/3601 秒解碼邊界回歸。 |
| 11/27–28 | 逾時、取消或清理失敗時拒絕新任務，保留程序識別供關閉時重試；損毀封包／影格及 WAV、MP4/M4A、WebM、MP3 宣告長度檢查。 |
| 11/24–28 | CI、CodeQL、相依安全更新及 freshness 檢查；11 項歷史 CodeQL 警示已修復；統一 main 分支，停用定期版本更新 PR。 |
| 11/29 | Microsoft Edge 158.0.4370.45、Firefox 159.0、WebKit 27.2 完整瀏覽器 E2E 通過（合成資料；SRT/VTT、PDF/DOCX、掃描與混合 PDF OCR、取消、隔離、匯出／匯入）；P0 品質門檻仍待原始教材與自然人聲驗證。 |
| 12/03 | Linux x64／ARM64 及 Windows RTX 3060 合成一小時轉錄與資源清理；Windows Job Object／Linux cgroup v2 活動 OCR 三瀏覽器正常與強制退出各六組整組清理。 |

## 近期：P0 與本機版驗收

| 工作 | 狀態與剩餘驗收 | 證據 |
| --- | --- | --- |
| **P0：多格式教材匯入** | 功能已實作；CPU 批次 60 分鐘 WebM、M4A、MP4 瀏覽器與跨人跨科隔離已有通過紀錄。Linux x64 CPU Small 批次一小時合成 M4A 通過（run 46454486700，395.94 秒、零 PID 限額與 OOM 事件、worker cgroup 清除）；Linux ARM64 正式預設（兩執行緒與獨立 VAD）一小時通過（run 46922172341，1250.46 秒、246 cues、末段 3599.99 秒、零 PID 限額事件、worker cgroup 清除）。Windows RTX 3060 Medium CUDA INT8 批次獨立 VAD 一小時重驗通過（526.89 秒、兩個程序 Handle 確認退出及當次暫存目錄清除）。原始教材與代表性自然人聲品質、上述硬體以外的負載，以及 11/28 舊暫存目錄清理仍待完成。詳見下方品質診斷及歷史證據。 | `docs/ACCEPTANCE.md` |
| 影音完整性與資源治理 | 五種格式已加入截斷檢查；無可信總長度的截斷仍可能漏判。Windows Job 宿主異常退出後兩層子程序清理已有實測；正常 HTTP 服務關閉已補上活動子程序、停滯上傳與分段慢速上傳取消、300 秒上傳總時限與暫存目錄清理回歸，Windows 宿主強制退出時的部分上傳與活動轉錄暫存清理已有合成 HTTP 實測；斷電仍待驗收。Linux delegated cgroup v2 已在 Ubuntu CI 通過五項整合測試，涵蓋核心記憶體／程序限制、累計 CPU watchdog、`setsid` 後代及宿主退出清理；其他 Linux 委派配置、其他 POSIX 平台及實際 OS 終止失敗清理仍待驗收。 | `SECURITY.md`、`docs/ACCEPTANCE.md` |
| OCR 與瀏覽器穩定性 | 跨科與跨學習者取消、初始化失敗及逾時後的 Worker 清理與重新辨識已通過合成 smoke；1,000 輪真 OCR、2,000 個 Worker 清理通過。20 頁大型掃描成功、21 頁拒絕；CPU Canvas 修改後 Chrome 158 連續 100 輪（2,000 頁）通過，逐頁結果、頁序、儲存、Worker 清理及無外部請求檢查通過；活動取樣 Private Bytes 峰值 1281.15 MiB，GC 後主 renderer 首末十輪平均 60.46→146.83 MiB，長期穩定性尚未證明。Windows Job Object 與 Linux cgroup v2 各完成 Chromium／Firefox／WebKit 的正常關閉與 OS 終止六組活動 OCR 實測，均在 fallback 清理前整組退出（Windows ActiveProcesses=0；Linux populated_before_cleanup=0）。160 頁掃描 PDF 配對診斷顯示，模擬壓力下 GPU 私有記憶體可回收，控制組等長等待後主 renderer 亦有相近幅度的回收；長期及實際 OS 壓力證據仍待驗收。原始教材 OCR 品質與長時間記憶體穩定性仍待驗收。 | `docs/ACCEPTANCE.md` |
| 教材來源與版本模型 | 本機版完成；仍需更多瀏覽器格式測試。 | `docs/ARCHITECTURE.md` |
| CI 穩定性 | 最新本機 Node 36 項、Python 工具 65 項及 freshness 19 項通過、1 項 POSIX 跳過；安裝、JS 語法及 diff 檢查通過。d422018 遠端 CI／CodeQL 成功。 | `docs/ACCEPTANCE.md`、GitHub Actions |

算式評分已保留字幕分隔及完整數值邊界；多聲線評測已修正語音選取失敗時靜默回退及重複音訊問題；WinRT 三聲線六組原始合成教材矩陣 Medium 原始門檻 3/6、等價門檻 0/6；完整 Large-v3 原始門檻 4/6、等價門檻 0/6，內角和仍誤辨；FLOAT16 重測同為 4/6、0/6，未改變正式預設；VAD 350 ms 診斷 held-out 兩套門檻均降為 3/6，未採用；通用課堂提示詞原始門檻 3/6、等價 0/6，held-out 兩套均 4/6，未採用；獨立 VAD 分段原始門檻 6/6、等價 0/6，held-out 兩套均 6/6；診斷 CLI 與正式轉錄共用 120 秒有界 VAD 分段；可透過 ADAPTIVE_DIAGNOSTIC_INDEPENDENT_VAD=1 選用，正式預設未改；Medium CUDA 批次一小時實測發現 padding 零長度尾段，已補文字保留與拒絕無效時間碼回歸，新增 GPU CIM 取樣容錯；修正後 Medium CUDA 批次獨立 VAD 3600 秒 PASS（194 cues，645.94 秒，DedicatedUsage 峰值 1390.86 MiB），轉錄程序已退出；更新後 120 秒實測 PASS（2 個程序 Handle 確認退出、當次暫存目錄清除），一小時重驗 PASS（526.89 秒、2 個程序確認退出、當次暫存目錄清除）；11/28 舊暫存目錄仍待獨立清理；獨立六句合成教材已納入可重現 CLI，Medium 原始及等價門檻重新驗收均 6/6、Turbo 修正繁簡映射後兩套門檻均 5/6（Hanhan 標準模式仍未達標）；原門檻仍未達標；RTX 3060 Small/Medium/Turbo CUDA INT8 180 秒轉錄成功；Medium/Turbo CUDA 批次 3600 秒轉錄成功（195.50/158.24 秒，專用 VRAM 取樣峰值 1486.86/1454.86 MiB）；Medium CUDA 標準模式 3600 秒亦成功（1331.97 秒，專用 VRAM 取樣峰值 1966.86 MiB，四個取樣 PID 退出及暫存目錄清除）；代表性品質及跨硬體負載待驗收。

獨立六句 held-out WinRT 三聲線 Large-v3 CUDA INT8_FLOAT16 測試，標準詞級時間戳 2/3、批次 3/3 通過，整體等價品質門檻 5/6；Hanhan 標準模式仍有「液態」誤辨及時間對齊失敗。此為合成語音泛化證據，不能替代自然人聲驗收。詳見 `docs/ACCEPTANCE.md`。

獨立 VAD 解碼參數診斷（Hanhan）：原始教材等價門檻 0/2，held-out 兩套門檻均 2/2；內角和仍誤辨，未採用參數調整。

**資料界線：** IndexedDB 僅提供邏輯隔離，尚無帳號級授權、加密或跨裝置同步。公開原始碼不代表授權公開部署；測試僅使用合成資料。

Large-v2 CUDA INT8_FLOAT16 獨立 VAD 三聲線標準及批次：原始教材及 held-out 各六組，原始及等價門檻共 12/12，兩組等價 CER 均 0%；原始教材原始 CER 6.25%、held-out CER 0%，四術語及兩算式全部正確。正式預設未改，合成無噪音語音結果；另以 SAPI Hanhan 正常、快速及慢速加 15 dB 噪音三條件各兩模式驗收，原始及等價門檻均 6/6，等價 CER 0%；自然人聲及跨硬體待驗收。詳見 `docs/ACCEPTANCE.md`。

Large-v2 正式 CUDA INT8 worker 3600 秒資源驗收於模型初始化記憶體配置失敗，原因待確認；4 GiB 限額與正式預設未改。d7b3e18 CI／CodeQL 成功。詳見驗收清冊。

Large-v2 30 秒有界診斷 INT8 與 INT8_FLOAT16 均初始化失敗，Job 峰值分別 4387254272、4384014336 bytes，4 GiB 限制未調整。458876b CI／CodeQL 均成功。

## 中期：條件成立再做

| 工作 | 觸發條件 | 驗收方式 | 執行者 | 證據 |
| --- | --- | --- | --- | --- |
| 真正的多帳號與授權 | 家人開始共用服務或各自裝置操作 | 後端逐筆驗證登入身分、學習者與科目權限；交叉存取均拒絕 | Codex | `SECURITY.md` |
| 雲端同步與復原 | 完成後端授權、備份與資料生命週期決策 | 跨裝置一致性、復原及刪除測試成功 | Codex | 待建立的部署文件 |
| AI 自適應診斷與回饋 | 蒐集非敏感匿名測試教材及評量規準 | 對比人工標準答案，測量提示品質、幻覺與錯誤回饋率 | Codex | `docs/ACCEPTANCE.md` |

## 刻意不做

| 項目 | 理由 | 重新考慮條件 |
| --- | --- | --- |
| 公開部署或啟用 GitHub Pages | 無登入與隱私邊界 | 完成伺服器端授權與隱私審核 |
| 將家人真實教材與作答加入 Git | 避免私密資料進入版本歷史 | 不考慮，僅允許合成測試資料 |
| 宣稱現有複習間隔為科學最佳 | 目前只有固定 1/3/7/14 天規則 | 有測量與實驗證據 |

## 維護規則

修改行為時同步更新測試、`docs/ACCEPTANCE.md`；改動資料模型同步更新 `docs/ARCHITECTURE.md`；每次交付前更新本檔並檢查 `npm test` 與 CI。已完成事項每個里程碑限一行，詳細數據及測試證據記入驗收、審查文件或 Git 歷史；合併同類紀錄並保留未完成驗收及限制。

2026-12-01：OCR 語言模型 HTTP 404 初始化失敗已修復，Chrome 實測失敗後無殘留 Worker、無未捕捉例外，恢復模型後可重新辨識。初始化逾時／取消與長期記憶體穩定性仍待驗收。

2026-12-01：OCR 初始化取消、逾時及模型失敗後的 Worker 清理與重新辨識，Chrome 合成資料故障注入通過；正式初始化逾時上限 60 秒。長期記憶體穩定性與真實教材／跨硬體驗收仍待完成。

2026-12-01: Direct synthetic OCR comparison, 30 recognitions per arm, completed with zero worker targets after each batch. Sampled renderer private memory increased 13.48 MiB with per-image workers and 106.50 MiB with one worker per ten images; retain the current lifecycle pending further evidence. Long-duration stability remains open. See docs/ACCEPTANCE.md.

2026-12-01: OCR isolation diagnostic (25 recognitions per arm): separate top-level pages kept two persistent renderer samples nearly flat; hidden same-origin iframe removal retained the growing renderer (28.08 to 45.00 MiB). Both arms reached zero worker targets. No production isolation change; long-duration stability remains open. See docs/ACCEPTANCE.md.

2026-12-01: OCR image-message transfer comparison (30 recognitions per arm): renderer private memory after GC increased 13.31 MiB with structured clone and 14.18 MiB with transferable buffers. Both arms matched the synthetic marker and reached zero worker targets. Retain the production message path; long-duration stability remains open. See docs/ACCEPTANCE.md.

2026-12-01: Linux real Whisper workflow adds an optional ARM64 hosted runner (x64 remains the default). The 3600-second synthetic cgroup acceptance on ARM64 is pending actual execution; representative speech and other hardware remain open.

2026-12-01: ARM64 one-hour synthetic Whisper run 46654093550 failed at the existing 1800-second timeout (HTTP 504); worker cgroup cleanup confirmed, PID and OOM events zero. ARM64 throughput remains open. See docs/ACCEPTANCE.md.

2026-12-01: ARM64 short two-thread PID diagnostic run 46667408918 stopped before transcription because the runner strace build lacks native stack support. Probe stack support and retain failed clone tracing on runners without it; rerun pending.

2026-12-01: ARM64 two-thread short diagnostic retry run 46667740621 completed the 60-second synthetic M4A in 31.69 s with 5 cues and cleanup. PID max events and failed clone3 calls both reached 210; native stack evidence is unavailable. The one-hour ARM64 throughput gate remains open. See docs/ACCEPTANCE.md.

2026-12-01: Add opt-in two-CPU affinity for the short Linux PID diagnostic to test whether constraining the process tree before native library initialization reduces ARM64 clone contention. Production defaults and resource limits remain unchanged; actual diagnostic evidence pending.

2026-12-01: ARM64 two-CPU affinity diagnostic run 46669548549 completed 60 seconds of synthetic M4A in 56.10 s with 306 PID-limit events and cleanup. Compared with the earlier unrestricted two-thread run (31.69 s, 210 events), this single-run comparison offers no support for adopting affinity. Keep it opt-in; ARM64 throughput remains open.

2026-12-01: Add opt-in same-runner ARM64 CPU Small int8/float32 comparison using 60-second synthetic HTTP jobs with one inference thread, existing resource limits and per-job cleanup. Production default remains int8; live evidence pending.

2026-12-01: ARM64 same-runner CPU compute diagnostic run 46671209556 passed both 60-second synthetic jobs. INT8: 43.73 s, 949567488 bytes peak memory; FP32: 77.44 s, 1729146880 bytes. Both had zero PID and memory events and confirmed worker cgroup cleanup. Retain INT8 production default; this short comparison does not establish representative recognition quality or satisfy the one-hour ARM64 throughput gate.

2026-12-01: Add opt-in same-runner ARM64 INT8 single-thread batch size 2/4 comparison with 120-second synthetic HTTP jobs and existing resource limits. Production batch size remains 2; live evidence pending.

2026-12-01: ARM64 batch-size diagnostic run 46673347576 passed both 120-second synthetic jobs. Batch 2: 77.43 s, 1302618112 bytes peak memory; batch 4: 73.11 s, 2079633408 bytes. Both had zero PID and memory events and confirmed worker cgroup cleanup. Keep batch 2 as the production default: the modest single-run wall-time improvement does not justify the higher memory footprint or establish one-hour throughput. Actual clip grouping was not independently measured.

2026-12-02: ARM64 single-thread phase profiling run 46769621961 passed a 600-second synthetic HTTP transcription in 377.86 s (39 cues, final cue 599.96 s), with zero PID and memory events and confirmed cgroup cleanup. Model generation, encoding and word alignment are visible costs; the selective profile is incomplete and cumulative times overlap. The 3600-second throughput gate remains open. See docs/ACCEPTANCE.md.

2026-12-01: Chrome memory-infra diagnostic after 30 synthetic OCR calls observed renderer private memory 30.57 to 43.37 MiB and browser-wide private memory 301.91 to 665.24 MiB; GPU private memory was 471.62 and 471.34 MiB after batches two and three. The renderer allocator event aggregation is incomplete; root cause and long-duration stability remain open. See docs/ACCEPTANCE.md.

2026-12-01: Corrected Chrome memory-infra event aggregation for 30 synthetic OCR calls. Main renderer CC effective-size accounting grew from 7.50 to 396.50 MiB; renderer private memory grew from 31.52 to 43.86 MiB. GPU process private memory plateaued near 469 MiB after 20 calls. CC suballocation and long-duration stability remain open. See docs/ACCEPTANCE.md.

2026-12-01: Paired Chrome OCR Canvas diagnostic identified retained GPU image-cache accounting. OCR downsampling now requests willReadFrequently; targeted initialization/cancellation and automated regression passed. The 2,000-page retest passed (100/100 rounds); sampled peak Private Bytes / Working Set were 1281.15 / 977.16 MiB. The main renderer post-GC Private Bytes first/last ten-round mean still increased from 60.46 to 146.83 MiB. All seven post-GC sampled browser process identities exited (one PID was reused by PowerShell). Renderer stability remains open. See docs/ACCEPTANCE.md.

2026-12-02: PDF rendering-only paired Canvas diagnostic completed 400 synthetic pages. The willReadFrequently option did not materially reduce end-of-run GPU or renderer private memory and took longer in this run; PDF rendering Canvas options are retained. Renderer stability remains open. See docs/ACCEPTANCE.md.

2026-12-02: Add opt-in ARM64 same-runner beam size 5/3 diagnostic using two 120-second synthetic HTTP jobs and per-job cgroup cleanup. Production beam size and resource limits remain unchanged; live results and representative quality pending.

2026-12-02: ARM64 same-runner beam comparison run 46773824991 completed both 120-second synthetic HTTP jobs. Beam 5: 75.57 s, 1309974528 bytes peak memory, 8 cues; beam 3: 42.85 s, 1135153152 bytes, 5 cues. Both had zero PID and memory events and per-job cleanup. Beam 3 reduced wall time 43.3% and peak memory 13.3%; cue counts differ, so representative recognition quality and one-hour throughput remain open. See docs/ACCEPTANCE.md.

2026-12-02: Windows CPU Small INT8 batch-2 single-thread paired synthetic teaching-quality diagnostic completed 12 cases (six identical-waveform pairs). Beam 5/3 raw gate passes were 2/6 and 1/6, equivalent gate passes 0/6 for both; total inference time was 203.28/196.75 s. Beam 3 degraded baseline fast and held-out clean recognition, so keep beam 5. ARM64 representative quality and one-hour throughput remain open. See docs/ACCEPTANCE.md.


2026-12-02: Paired synthetic PDF memory diagnostic completed 60 render/PNG-only pages and 60 full OCR pages, using three 20-page rounds per fresh browser. Final GPU private memory was 646.83/644.26 MiB, respectively; both arms had zero worker targets and external page requests after each round. OCR detailed trace was incomplete, so allocator attribution and long-duration stability remain open. See docs/ACCEPTANCE.md.

2026-12-02: Full OCR memory-infra trace completed using CDP ReturnAsStream (60 synthetic scanned pages). Final main-renderer CC image-cache accounting was 769935840 bytes; GPU private memory plateaued near 638 MiB. All eight sampled PIDs were absent in a subsequent lookup. PDF rendering cache remains a diagnostic target; long-duration stability is open. See docs/ACCEPTANCE.md.

2026-12-02: Paired PDF render/PNG diagnostic (120 synthetic pages) found disabling both isOffscreenCanvasSupported and isImageDecoderSupported reduced final GPU private memory from 645.30 to 473.60 MiB, but increased summed rendering time from 6.51 to 25.75 s and changed PNG hashes. Keep production defaults pending isolated-option and OCR-quality evidence. See docs/ACCEPTANCE.md.

2026-12-02: Three-arm PDF render and OCR diagnostic (120 synthetic pages) isolated the image decoder setting. Disabling isImageDecoderSupported reduced final GPU private memory 638.61 to 351.48 MiB, but increased renderer total 100.98 to 143.76 MiB and two-round wall time 39.12 to 59.01 s. All arms recognized every synthetic page exactly after whitespace normalization. Offscreen-only change offered smaller GPU reduction. Production defaults retained pending representative-quality and long-duration evidence. See docs/ACCEPTANCE.md.

2026-12-02: Varied synthetic scanned-PDF paired OCR diagnostic (24 pages) found identical aggregate CER 2.857% and 10/12 exact pages per arm, but distinct normalized-text hashes. Decoder-off reduced final GPU private memory 394.40 to 282.80 MiB, increased aggregate renderer memory 101.21 to 143.86 MiB and elapsed time 9.18 to 13.90 s. Keep production defaults; representative source material and long-run stability remain open. See docs/ACCEPTANCE.md.


2026-12-02: The Windows active OCR browser-close smoke is now reproducible via --engine chromium/firefox/webkit. All three passed with 8/7/7 live sampled process handles exiting after close; see docs/ACCEPTANCE.md. P0 remains open.

2026-12-02: Add opt-in same-runner ARM64 native thread-count snapshots for one and two CPU inference threads using 60-second synthetic HTTP jobs under existing resource limits. Live comparison pending.


2026-12-02: ARM64 same-runner thread-count diagnostic run 46877188956 completed both 60-second synthetic jobs. One/two inference threads: wall 42.99/24.19 s, worker CPU 42.828210/55.055360 s, peak memory 948379648/1035264000 bytes, PID-limit events 0/181. Both produced 5 cues ending at 60.0 s, with no memory events and per-job cgroup cleanup. Two threads reduced wall time by 43.7% but the PID-limit events preclude adopting that configuration. Native pool source and one-hour throughput remain open. See docs/ACCEPTANCE.md.

2026-12-02: The CTranslate2 v4.9.1 ARM64 wheel build script enables OpenMP, OpenBLAS and Ruy; its CPU backend source selects Ruy for INT8 and OpenBLAS for FP32. Enable CT2_VERBOSE=1 only in the opt-in thread-count diagnostic to capture the installed wheel runtime backend and ISA. Actions run 46879964222 (job 143456091961, commit 05ff147, success) confirmed NEON, OpenBLAS SGEMM, Ruy GEMM_S8, and selected compute type int8_float32 in both arms. One/two threads: wall 42.63/23.77 s, peak memory 948908032/1036869632 bytes, PID-limit events 0/197. Both yielded 5 cues ending at 60.0 s and cleaned up the worker cgroup. Native clone attribution and one-hour throughput remain open; production configuration and limits are unchanged.

2026-12-02: ARM64 PID diagnostic can build a stack-enabled strace from the runner signed Ubuntu source archive when the installed tracer lacks -k. Explicit diagnostic tracer is checked before use. Local npm tests (36/36), JavaScript syntax, workflow YAML parsing, Bash syntax (three workflow scripts), and git diff --check passed. Native stack capture and one-hour throughput remain pending.

2026-12-02: ARM64 two-thread PID stack diagnostic, commit 30e18e9385b61f12e3cfc1dc3e43a62f28cb79ff, Actions run 46895502017 / job 143510665408 (success; status chunk 9042ba, stack log 5c4b1b). Signed Ubuntu source build of strace linked libdw and captured native frames. Synthetic 60-second M4A (1524902 bytes): 5 cues, final cue 60.0 s, wall 30.91 s, worker CPU 68.134783 s, peak memory 1035390976 bytes, pids.events max 204, 204 EAGAIN clone3 failures, worker cgroup cleanup confirmed. Sampled native frames show pthread_create called from ONNX Runtime; internal symbols are stripped, so precise pool attribution remains open. The earlier global VAD pool experiment worsened contention on x64 and was withdrawn; retain current production settings and caps pending a distinct mitigation. One-hour ARM64 throughput and representative quality remain open.

2026-12-02: ARM64 phase PID diagnostic, commit d39b5a34ddbdf0c0e4ad229c051bf3322d41441e, Actions run 46906067927 / job 143548478018 (success; phase log chunk 3d338d; native stack/version chunk 831346). Synthetic 60-second M4A: 5 cues, final cue 60.0 s, wall 31.98 s, worker CPU 70.099867 s, peak memory 1035681792 bytes, cleanup confirmed. PID events remained zero through decode, model construction, VAD and transcribe initialization, reached 201 at first yielded segment and 204 at render completion. Native pthread_create failure originated in ONNX Runtime 1.32.0; faster-whisper 1.2.1 and CTranslate2 4.9.1 were installed. Exact internal pool remains unknown. Further phase probes distinguish encoding, batch generation and alignment without changing production defaults or acceptance caps. ARM64 hour and representative quality remain open.

2026-12-02: ARM64 two-thread stage diagnostic, commit b5d1ac31d58aa544a3a0e498190c7bc2188b0067, Actions run 46907795355 / job 143554670026 (success). Synthetic 60-second M4A: 5 cues, last cue 60.0 s, wall 32.14 s, CPU 70.519037 s, peak memory 1037103104 bytes; worker cgroup cleanup confirmed. PID limit events: zero through the first encode, 177 after batch generation, 206 after alignment, unchanged through completion. The first EAGAIN occurred during generation; sampled stacks again include ONNX Runtime native frames. Exact thread pool and causal mechanism remain unresolved. ARM64 hour acceptance remains open.


2026-12-02: ARM64 two-thread VAD preload comparison, commit 9e8eb31536ecf6c13d41fc0433ab6368d6068add, Actions run 46909422915 / job 143560473667 (success). Same-runner sequential 60-second synthetic M4A jobs (1524902 bytes) with preload off/on: wall 25.03/24.62 s, CPU 56.565919/56.586302 s, peak memory 1036042240/1046155264 bytes, PID max events 183/251. Both returned 5 cues ending at 60.0 s and confirmed worker cgroup cleanup. Preload reduced wall time by 1.6% but increased PID events by 37.2%; retain default preload off. Opt-in diagnostic remains available. ARM64 one-hour throughput, zero PID events and representative quality remain open.

2026-12-02: Added opt-in ARM64 two-thread paired VAD process isolation diagnostic. The same Silero options and explicit clip timestamps are used; the VAD child exits before inference and remains within the worker cgroup. Production defaults are unchanged. The diagnostic compares 60-second synthetic HTTP jobs and cleanup.

2026-12-02: ARM64 paired VAD isolation run 46912723417 / job 143572239333, commit 581fc742878ab55f34d056c84287eb7f73200701, success. Same-runner synthetic 60-second M4A (1524902 bytes), isolation off/on: wall 23.77/24.13 s, peak memory 1035653120/969633792 bytes, PID max events 169/0. Both returned 5 cues ending at 60.0 s and removed the worker cgroup. The parent retained 4/3 threads after VAD. Isolation eliminated observed PID-limit events in this sample with a 1.51% wall-time increase; exact native pool attribution remains open. Added opt-in full-hour ARM64 two-thread isolated VAD acceptance with unchanged production defaults and resource caps. Full-hour results and representative quality are pending.

2026-12-03: ARM64 opt-in two-thread isolated VAD full-hour diagnostic, commit f93d57f4af8ccd1bbda6b747655a5a4382063364, Actions run 46914442669 / job 143578468046, success. Synthetic 3600-second M4A (91338150 bytes): 246 cues ending at 3599.99 s, wall 1190.82 s, worker CPU 2840.104061 s, peak memory 1457627136 bytes, zero PID-limit and memory events, and worker cgroup cleanup. Based on this evidence Linux ARM64 CPU batched inference now defaults to two threads and isolated VAD; other platform defaults and all resource caps are unchanged. The normal acceptance workflow omits diagnostic overrides. Local transcription regression 26/26, quality matrix 13/13, resource smoke 6/6 and JavaScript tests 36/36 passed; five Linux-only cgroup tests skipped on Windows. Exact production-default ARM64 hour was pending at this diagnostic checkpoint.

2026-12-03: Linux ARM64 production-default one-hour HTTP acceptance, commit e46fb417929d7044ecd36df1dcccc54f074224f0, Actions run 46922172341 / job 143606545014 (success). Synthetic 3600-second M4A (91338150 bytes): 246 cues ending at 3599.99 s, wall 1250.46 s, worker CPU 2981.872008 s, peak memory 1412198400 bytes, PID max events 0, worker cgroup cleanup confirmed. No diagnostic overrides were supplied. Representative natural speech and teaching-material quality remain pending.

2026-12-03: Windows Chromium 158.0.8127.89 active synthetic OCR controlled crash via CDP Browser.crash (isolated browser identity checked against new descendant PIDs), one live worker target, 8/8 retained process handles exited in 0.517 s (chunk 31752e, exit 0). Normal close regression 8/8 in 0.630 s (chunk a52807, exit 0). This validates controlled Chromium crash and sampled process exits. Windows direct OS termination was also exercised using --os-terminate and the isolated Chromium root process handle during active synthetic OCR (Chrome 158.0.8127.89, one live worker target, chunk 45511f, exit 0): 8/8 retained process handles exited in 0.319 s. Windows Firefox 159.0 and WebKit 27.2 also exercised OS termination of the unique newly launched process-tree root during unsettled synthetic OCR (chunk f6fea2, exit 0): 7/7 retained handles exited in each engine, in 1.282 and 0.333 seconds respectively. These results cover the launch root and sampled process exits; direct browser-engine identity for non-Chromium and other platforms remain open.

2026-12-03: Added Linux active OCR browser exit smoke using retained pidfds and a manually dispatched three-engine Ubuntu workflow covering normal close and OS termination. Windows Chromium regression was exercised (8/8 sampled identities exited, 0.177 s, chunk a54b8b). Linux execution remains pending; sampled identities do not establish exhaustive descendant exit. P0 remains open.

2026-12-03: Linux active synthetic OCR browser exit, commit efcc83011e894f282661a670b6b8058234b58cc0, Actions run 46931841410, success (all three jobs). Normal close/OS termination: Chromium 6/6 sampled pidfds in each mode, 0.032/0.037 s (job 143642345280); Firefox 7/7, 0.310/0.086 s (job 143642345190); WebKit 4/4, 0.471/0.079 s (job 143642344968). WebKit forced test explicitly identified and signaled MiniBrowser PID 5059, and all retained launch-shell, browser, network and web process identities exited. This resolves the engine-root selection failure in the Linux WebKit test; killing the shell alone previously left the engine alive. The tested identities are sampled; exhaustive browser process-tree cleanup, direct Windows non-Chromium engine identity, representative media quality and long-duration OCR stability remain open. P0 remains open.

2026-12-03: Windows direct OS termination during unsettled synthetic OCR now selects the retained browser engine identity using the sampled process ancestry. Firefox 159.0 selected firefox.exe engine PID 9904 (launcher child with content-process descendants); WebKit 27.2 selected Playwright.exe PID 58832 (network/GPU/web children). Both smokes exited 0 (chunk 1da0ae), with 7/7 retained identities exited in 1.686 and 1.174 seconds respectively, including identification overhead. Selection fails closed on ambiguous or missing identities. Exhaustive process-tree coverage, representative media quality and long-duration OCR stability remain open. P0 remains open.

2026-12-03: Windows isolated Job Object active synthetic OCR exit matrix (chunks d66ce5, d9b036, efeace; exit 0). Six normal-close/OS-termination cases passed. Chromium 158.0.8127.89 total job members 11/11, peak sampled active 11/11, exit 0.337/0.160 s; Firefox 159.0 total 11/12, peak 10/11, exit 0.566/1.514 s; WebKit 27.2 total 10/11, peak 10/11, exit 0.213/1.347 s. Every isolated job reached ActiveProcesses=0 before fallback cleanup. Membership includes the smoke harness, Playwright driver and transient descendants; breakaway is disabled and the child is assigned before resume. This establishes complete isolated Windows job membership exit in these synthetic cases. Linux group coverage, representative quality and long-duration OCR stability remain open. P0 remains open.

2026-12-03: Linux isolated cgroup v2 active synthetic OCR exit matrix, commit 2f445797e4c26c150dad296d9fa2323c4375d04d, [Actions run 46934154695](https://github.com/SanHsien/adaptive-learning-os/actions/runs/46934154695), success (watch chunk 848a8b, logs 312000). Normal close/OS termination: Chromium 6/6 sampled identities, 0.027/0.026 s, peak sampled cgroup processes 8/8 (job 143651068805); Firefox 7/7, 0.344/0.070 s, peak 9/9 (job 143651068647); WebKit 4/4, 0.460/0.078 s, peak 6/6 (job 143651068791). All six wrappers exited 0 with populated_before_cleanup=0 before fallback cgroup.kill; WebKit forced test targeted MiniBrowser PID 4970. The kernel populated state covers the entire isolated cgroup including its harness, driver and descendants, with browser execution under the unprivileged runner identity. This establishes complete isolated Linux cgroup process exit in the six tested synthetic cases. Representative media quality and long-duration OCR stability remain open. P0 remains open.

2026-12-03: Chrome synthetic direct OCR memory-pressure diagnostic (session 4765, chunks 835ec2 and 529d1b, exit 0). Forty production recognizeImage calls on a 1555 x 2200 synthetic image, in four batches of ten, all contained the expected Chinese marker after space removal; zero worker targets at every GC-following sample. Before and three seconds after a CDP simulated critical memory-pressure notification, sampled total private memory fell from 314.42 to 239.28 MiB, GPU private memory from 148.58 to 76.15 MiB, and the growing renderer PID 21356 from 42.36 to 41.25 MiB. After ten further recognitions these values were 241.43, 76.00 and 43.38 MiB respectively. JS used heap remained approximately 1.98 MiB after warm-up. This supports reclaimability of GPU allocations in the tested synthetic direct OCR case; it does not establish long-duration scanned PDF stability or renderer allocation attribution. Browser close returned; independent PID exit and external-request monitoring were not performed. No production change. P0 remains open.

2026-12-03: Windows Chrome 158.0.8127.89 scanned PDF memory-pressure diagnostic (session 45590, chunks d91673 and c3b4d9, exit 0). Four production parseMaterialFile rounds of 20 synthetic pages (80 pages), called directly in the browser without UI storage. Baseline and post-GC rounds 1–3 total private memory (MiB): 257.30/820.41/834.52/836.23; GPU: 111.72/624.12/639.49/639.95; main renderer: 31.35/55.96/57.62/59.11. After a simulated CDP critical memory-pressure notification, three-second wait and GC: total/GPU/renderer 617.44/431.57/53.60 MiB; after round 4: 512.09/325.60/56.61 MiB. JS used heap baseline and subsequent samples (bytes): 1574844/2980304/2983648/2992904/2992904/2994644. All rounds returned 20 ordered markers and nonempty page text with identical full-text SHA256 5e3776ed01b5f033c975b1f9494786166e79390ea2127be30ed390fe8eb3cbcc; round times 15.43/16.85/16.98/16.89 s. Zero worker targets at every sample and no observed external page requests; browser close returned. This supports reclaimability under simulated pressure for scanned PDF OCR. This diagnostic had no paired no-pressure control, peak sampling, independent PID exit check or ground-truth OCR accuracy comparison. Long-duration memory stability and representative media quality remain open. No production change. P0 remains open.

2026-12-03: Windows Chrome 158.0.8127.89 paired scanned PDF memory-pressure diagnostic (session 20032, chunks b0b818/7fa212/4a4876, exit 0). Two fresh browser sessions, control first, pressure second, each four direct production parseMaterialFile rounds of 20 identical synthetic scanned pages without UI storage (160 pages total). Both arms waited three seconds and collected GC after round 3; only the pressure arm received a CDP simulated critical memory-pressure notification. Sampled total private memory (MiB), control/pressure: baseline 259.34/257.43, round 1 815.51/813.91, round 2 828.98/830.62, round 3 899.72/901.91, after wait 832.04/624.46, round 4 826.27/512.57. GPU before/after wait: control 639.49/638.99, pressure 644.30/438.89; final 638.88/332.25. Main renderer before/after wait: control 125.64/58.46, pressure 123.66/56.51; final 56.53/53.12. JS used heap was identical across corresponding samples (bytes): 1575536/2981732/2985076/2994780/2994780/2996520. All eight rounds returned 20 ordered nonempty page results with identical full-text SHA256 5e3776ed01b5f033c975b1f9494786166e79390ea2127be30ed390fe8eb3cbcc, zero sampled worker targets and no observed external page requests. Round durations (s): control 15.05/17.00/17.64/17.02, pressure 15.32/17.44/17.12/16.73. Both browser closes returned; independent Get-Process found zero of 14 sampled PIDs (chunk cc2034, exit 0). This supports GPU reclaimability specifically under simulated pressure and comparable transient main-renderer recovery after waiting in both arms. Natural OS pressure, peak memory, ground-truth OCR accuracy, and long-duration stability remain unverified. No production change. P0 remains open.

## 2026-12-03 更新前首頁驗收摘要（歷史快照）

| 工作 | 當時狀態與剩餘驗收 | 證據 |
| --- | --- | --- |
| **P0：多格式教材匯入** | 功能已實作；CPU 批次 60 分鐘 WebM、M4A、MP4 瀏覽器與跨人跨科隔離已有通過紀錄。RTX 3060 上獨立合成教材 Medium CUDA INT8_FLOAT16 標準及批次矩陣 6/6，Turbo 5/6；同機 Medium CPU INT8 三聲線標準及批次矩陣 6/6。合成語音結果尚不能代表自然人聲。原始教學教材矩陣、自然人聲品質及跨硬體負載仍待完成；Linux delegated cgroup CPU Small 批次 60 分鐘合成 M4A 真模型實測及退出清理通過（run 46329736747，407.58 秒）；限制 Linux 音訊解碼執行緒後再次實測成功（run 46331091382，405.01 秒），PID 限額事件仍有 754 次，原因待查。 (60-second PID diagnostic run 46332736450: 19 EAGAIN clone3 calls, ONNX Runtime native frames; exact cause and mitigation pending. Global pool experiment run 46334868074: 75 EAGAIN versus 19, 15 versus 3 cues; experimental option removed. CPU single-thread run 46336094394: zero PID events, 13.87 s, 15 cues; 3600-second single-thread run 46336448079: PASS, 758.79 s, 183 cues, zero PID events and OOM, cleanup confirmed; Linux production default changed to one thread; two threads remain available for explicit diagnostics. Production-equivalent single-thread workflow run 46454486700: PASS, 395.94 s, 295 cues, final cue 3599.92 s, zero PID events and OOM, cleanup confirmed; workflow explicitly sets the single-thread flag, while the unset default is covered by unit tests.) Windows RTX 3060 Medium CUDA INT8 批次 3600 秒獨立 VAD smoke PASS，194 cues、3599.988 秒、645.94 秒 wall、Working Set 峰值 1940.4 MiB、GPU DedicatedUsage 峰值 1390.86 MiB；GPU 170 次取樣中 164 次取得 counter rows、2 次查詢錯誤，容錯測試 4/4。轉錄程序已退出；更新後 120 秒實測 PASS（2 個程序 Handle 確認退出、當次暫存目錄清除），一小時重驗 PASS（526.89 秒、2 個程序確認退出、當次暫存目錄清除）；11/28 舊暫存目錄仍待獨立清理。 | `docs/ACCEPTANCE.md` |
| OCR 與瀏覽器穩定性 | 跨科及跨學習者取消已驗證；修正終止後辨識 Promise 懸置，Chromium E2E 正常退出；1000 輪真 OCR（2000 個 Worker 全數銷毀）通過；瀏覽器 Private Bytes 112.55→225.00 MiB，程序別及控制組診斷顯示增量主要位於 renderer，Tesseract 初始化／終止已有顯著增量，長期穩定性待證、大型掃描 20 頁成功及 21 頁拒絕通過；主動釋放 Canvas 與 PDF 頁面資源後，20 頁大型掃描連續 10 輪成功（200 頁），Private Bytes 活動取樣峰值 331.04 MiB、GC 後 136.55–146.03 MiB；Chrome 158 OCR 執行中關閉後，7 個程序均確認退出；2026-12-02 Firefox 159.0／WebKit 27.2 在實際 OCR Promise 尚未完成時正常關閉，各 7 個取樣後代程序均退出（1.201／0.316 秒，exit 0）；強制終止及其他 OS 尚待驗收；同版 Chrome 大型掃描連續 50 輪成功（1,000 頁），每輪 20 頁、每份 3,153,518 bytes，逐頁非空／頁序／儲存、Worker 清理及無外部請求均通過；Chrome 多程序 Private Bytes／Working Set 活動取樣峰值約 1,242／974 MiB，GC 後 Private Bytes 通常約 850–924 MiB，第 11 輪短暫達 981.88 MiB（同時出現 Chrome on_device_model 程序），最後一輪 923.87 MiB；exit 0、Browser closed，取樣 7 個 OS PID 均已退出。2026-12-01 Chrome 158.0.8127.89 連續 100 輪（2,000 頁）PASS、exit 0，8 個取樣 PID 均退出；Private Bytes／Working Set 取樣峰值 1,285.79／1,052.39 MiB，GC 後 renderer Private Bytes 首末 10 輪平均 102.64→193.50 MiB，持續增量尚未定位；不儲存教材對照 10 輪（200 頁）通過，教材版本固定 1，GC 後 renderer 合計 105.46→109.91 MiB、JS heap 4.228→4.421 MiB、DOM 626→626；無版本累積仍觀察到增量；同版 Chrome 配對兩組各 10 輪（400 頁）通過，主要取樣 renderer 增量不儲存 +6.30 MiB、儲存 +7.88 MiB，DOM 分別 +0、+54，6 個取樣 renderer PID 均退出；版本累積不足以單獨解釋增量，長期穩定性仍待驗收。 | `docs/ACCEPTANCE.md` |
