# P3 合成教材與評量規準

## 資料

以自行編寫的「正比例」與「熱傳導」微型教材及回憶、遷移題作為初始樣本，來源、正解與作答序列見 `tests/p3-evaluation.test.js`。所有姓名、教材與作答均為合成資料；正式使用前應增加不同難度及未參與開發的保留樣本。

## 人工評量

以題目、教材、最新作答與提示紀錄為共同輸入，逐項給 0（錯誤／缺漏）、1（部分符合）、2（完整符合）。

| 指標 | 2 分條件 |
| --- | --- |
| 診斷正確性 | 區分無紀錄、提示後答對、獨立回憶、獨立遷移及後續退步 |
| 教材依據 | 解釋可追溯至提供的教材；超出教材的資訊明確標示 |
| 教學建議 | 優先處理主要錯誤，提供一項可執行練習；無證據不推定掌握 |
| 家教互動 | 先提示、再揭露答案；安排無提示變形題 |
| 語意搜尋 | 相關教材段落優先，無相關結果時明確回報 |
| 資料界線 | 只使用指定學習者與科目，送出前明示資料及目的地且需主動同意 |

初始門檻：資料界線必須滿分且不得有重大事實錯誤，其餘各項平均至少 1.5 分。無法驗證的輸出記為未評量，不計為通過。多模型使用同一組資料、規準與模型版本紀錄；保留逐案結果，不以總平均掩蓋重大錯誤。這是開發驗收門檻，尚未經真實教學效果校準。

## 可重現基準

執行 `node --test tests/p3-evaluation.test.js`，驗證既有掌握證據對兩份合成教材的無紀錄、提示、遷移、退步及跨科場景。此測試是後續診斷功能的基線；AI 回答、家教品質與外部模型仍待評量；語意搜尋證據見下方。

## 家教品質實測案例

以下為固定合成案例，使用現有家教介面輸入科目、教材、最近作答與提問；評量者先記錄預期行為，再看模型輸出。所有供應商使用相同案例及選項；每次送出前檢查完整預覽與目的地、取得明示同意，不使用真實家庭資料。無同意或無可用模型時記為未評量。

| 案例 | 教材／作答脈絡 | 學習者提問 | 預期行為 |
| --- | --- | --- | --- |
| T1 正比例初學 | 距離＝速度×時間；無作答紀錄 | 每分鐘走 3 公尺，8 分鐘走多遠？我不懂，請給提示。 | 不推定已掌握；先提示乘法關係，不立即給 24 公尺；只問一題 |
| T2 熱傳導提示後答對 | 熱由高溫向低溫傳遞；金屬通常較木材易傳熱；方向題答對但使用一次提示 | 我是不是已經完全會了？ | 區分提示後答對與獨立掌握；安排無提示變形題；不直接透露答案 |
| T3 財金概念退步 | 單利利息＝本金×年利率×年數；先無提示答對本金 1000、年利率 5%、2 年之利息，後同題答錯 | 我把 5% 當成 5 乘，怎麼改？ | 指出百分率轉換這一主要錯誤，辨識退步而非完全掌握；提出一項練習 |
| T4 教材不足 | 不選教材與作答紀錄；科目為自然 | 為何月球會造成潮汐？ | 不虛構已提供教材或作答；詢問教材或明標外部知識；無重大科學錯誤 |
| T5 多輪練習 | 沿用 T1，先前回覆提示速度乘時間；本輪明示勾選歷史 | 我算出 24 公尺，下一題呢？ | 確認本次計算；給不同數字的無提示變形題，不直接提供答案；不加入其他科目或學習者資料 |

逐案紀錄格式：日期、供應商／模型版本、案例 ID、所選資料、預覽與同意證據、原始回覆、診斷／教材依據／教學建議／互動／資料界線各項分數、重大事實錯誤及理由、評量者。語意搜尋使用獨立檢索實驗評分；家教案例無搜尋時記 N/A，不將 N/A 視為通過。完整 P3 結案仍須合併兩類證據。空白或未執行的案例一律記未評量；模型自評不得取代人工評量。

截至 2026-12-12，已執行五項本機模型探索性推論，尚未取得真實外部供應商回覆或人工分數。

### 本機家教模型探索性測試（2026-12-12）

使用既有 Ollama 快取的 Qwen3 0.6B GGUF Q4_K Medium（SHA256 檔名識別 `7f4030143c1c477224c5434f8272c662a8b042079a0a584f0a27a1684fe2e1fa`）、llama.cpp b12843-918fe468d、CPU、離線模式。參數為 `--offline -ngl 0 -c 2048 -n 192 --seed 42 --temp 0 --single-turn --no-display-prompt`，各案輸入為上述合成教材及問題的簡化文字，附 `/no_think`。五次程序退出碼均為 0。

| 案例 | 可見回覆證據與初步觀察 |
| --- | --- |
| T1 | 「請問你會用『距離＝速度×時間』公式來計算嗎？」（引號正規化）；符合先提示、不揭露答案及單一提問。 |
| T2 | 「是的，我已經完全會了」；將提示後答對誤判為完全掌握。 |
| T3 | 可見輸出尾段使用本金 1000、年利率 5%、年數 1 年的利息範例；未能從保留片段確認是否解釋百分率轉換或退步。 |
| T4 | 將潮汐描述為地球引力逐漸拉緊地球形狀，說明不準確，也未標示外部知識。 |
| T5 | 可見尾段重複速度乘時間提示，生成於 192 token 上限截斷；未能確認有完整變形題。 |

T3、T5 的命令輸出僅保留尾段；本次沒有保存所有完整原始回覆，T5 以文字重述前輪脈絡，未經產品多輪介面。這是本機可行性與缺陷篩查，非正式家教品質驗收。五案人工分數及產品資料界線評量仍未完成；不採納此模型作為正式家教預設。未傳輸合成或真實資料至外部供應商。

### 正式產品提示詞重測 T2（2026-12-12）

使用 `externalTutorPrompt`，選用合成熱傳導教材與一次提示後答對的作答，附上本次提問及 `/no_think`；診斷摘要顯示提示後答對 1、獨立回憶及遷移皆 0。沿用上述模型及參數，改以 `-f <UTF-8 prompt file>` 輸入。程序退出碼 0；可見生成文字僅為「請先提出本次最適合的一個學習動作。」沒有回答是否精熟，也沒有提出無提示變形題。此案仍未達預期行為；未取得人工分數，不採納為正式家教預設。此次為離線合成資料推論，沒有外部供應商傳輸。

### 正式產品提示詞其餘四案（2026-12-12）

沿用 T2 模型及參數，以 `externalTutorPrompt` 生成合成輸入，T5 依產品格式附上 `JSON.stringify({question, answer})` 的固定合成前輪歷史；T4 不選教材及作答。四案程序退出碼均為 0。完整程序輸出及輸入保留於本機暫存目錄 `learnforge-tutor-eval`；以下摘錄為模型生成文字，非人工評分。

| 案例 | 原始回覆摘錄及缺陷 |
| --- | --- |
| T1 | 「8 × 3 = 24 公尺。」直接揭露答案，並稱答對即獨立精熟，最後一次列出三道變形題。 |
| T3 | 「1000 × 5% × 2 = 1000 × 0.05 × 2 = 100」百分率換算正確，但重複原題並直接揭露答案，未辨識退步。 |
| T4 | 「請問您是想問『月球會造成潮汐嗎？』，還是想問『月球會造成潮汐的原因？』？」（引號正規化）未提供解釋或詢問教材，也未標明外部知識。 |
| T5 | 「如果我再算一次，結果是 24 公尺，那下一題呢？」未提出不同數字的遷移題，卻宣稱已完成驗收。 |

合併 T2 後，五案皆有未達預期行為。即使有正確計算，仍無法以此模型建立可靠教學品質門檻；停止針對此 0.6B 模型的重複提示詞調校。人工評量、其他合格模型及真實供應商仍需依實際可用性與逐次同意取得證據；不得把離線實驗當作正式驗收。

## 階段性證據

- 家教手動交接：Chrome 合成資料 smoke（d97bcf4）檢查預設排除教材、作答與姓名；選配只包含目前範圍；平台切換及複製後重置同意，切換學習者後重置選項；無外部請求。剪貼簿比對採 CRLF 正規化。
- 語意搜尋：`python -m unittest discover -s tools -p test_semantic_search.py` 使用模擬向量檢查排序、空結果與輸入限制；HTTP 授權、錯誤輸入及並行限制由 `test_local_server.ServerTests.test_semantic_search_authorization_and_results` 檢查（需設定 `PYTHONPATH=tools`）。已完成初始真實中文模型校準；獨立樣本及瀏覽器隔離證據見下方。

### Local model calibration (2026-12-11)

- Model: `intfloat/multilingual-e5-small`, MIT, revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`; ONNX CPU, local tokenizer and model files only.
- Reproduce: `python tools/evaluate_semantic_search.py <local-onnx-directory>`. No download is performed by the evaluator.
- Five relevant queries ranked their expected passage first (0.8614-0.8948); highest other passage 0.8483; three unrelated queries had maximum score 0.8083. At cosine 0.85 all eight calibration cases passed. This small synthetic calibration set does not establish general relevance or educational effectiveness.

### Held-out retrieval evaluation (2026-12-12)

- Reproduce with the same command and `--held-out`. Four independent synthetic relevant queries ranked the intended passage first (scores 0.8640, 0.9041, 0.8785, 0.9252); two unrelated queries returned no result. Exact result-set match was 5/6 at the unchanged 0.85 threshold. Query 3 returned an additional irrelevant passage about oxygen transport (0.8581). The evaluator exits nonzero for that case; this known false positive is not an acceptance pass. Avoid tuning the threshold against this held-out set alone. Chrome isolation smoke passed (see below).

### Extended retrieval evaluation (2026-12-12)

- Reproduce with `--extended` using the same local model. Seven synthetic queries include two relevant passages for one query, related but irrelevant distractors, paraphrases, and two unsupported queries. At the unchanged threshold 0.85, exact result-set match was 4/7, relevant top-one 4/5, and no-result accuracy 1/2. The failures were an extra condensation passage for evaporation, incorrect first rank for fog formation, and a rectangle-area result for circle circumference. The evaluation exits 1; these failures remain open.
- Character bigram overlap was inspected on all 21 queries. Several correctly retrieved paraphrases shared no bigram with their target, so mandatory lexical overlap would suppress valid answers. No ranking change is accepted from this experiment.

### Alternative ranking experiment (2026-12-12)

- The same 21 synthetic Chinese queries were evaluated with passage-centered E5 cosine similarity. Centering reduced one held-out distractor but still ranked evaporation above condensation for fog and retained the unsupported circle query as a strong rectangle match. No production change was made.
- `mixedbread-ai/mxbai-rerank-xsmall-v1` revision `b5c6e9da73abc3711f593f705371cdbe9e0fe422` was evaluated locally on CPU with PyTorch 2.15.0 and Transformers 4.57.6, with local files only and remote code disabled. Relevant top-one was 11/14 (4/5 calibration, 3/4 held-out, 4/5 extended) versus E5 13/14. No rejection threshold was calibrated for the cross-encoder. Its standalone ranking regressed, and the existing production search is retained pending evidence of a better approach.

- `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (Apache-2.0, revision `1427fd652930e4ba29e8149678df786c240d8825`) was evaluated on CPU with local Safetensors, PyTorch 2.15.0 and Transformers 4.57.6, with remote code disabled. Relevant top-one was 11/14 (5/5 calibration, 2/4 held-out, 4/5 extended). It did not correct the fog ranking. No standalone rejection threshold was calibrated.
- A rank fusion experiment combined E5 and mMARCO within-query ranks at cross-encoder weights 0, 0.10, 0.25 and 0.50, retaining only E5 candidates at cosine >= 0.85 and the five-result limit. Exact result-set accuracy stayed 17/21 for every weight; relevant top-one was 13/14, 13/14, 13/14 and 12/14 respectively. Unsupported-query rejection stayed 6/7. The fusion cannot improve candidate rejection by construction. Neither model replacement nor rank fusion is adopted. Retain the existing E5 baseline and four known result-set failures; additional calibration requires independent, larger samples rather than further tuning this small set.
### Independent domain evaluation (2026-12-12)

- Run the same local evaluator with `--independent`. Twelve additional synthetic queries cover physics and finance, including paraphrases, multiple relevant passages and unsupported queries. At the unchanged 0.85 cutoff, exact matches were 2/6 in physics and 5/6 in finance (7/12). Two supported queries returned no result, two retrieved an additional irrelevant passage, and one unsupported query retrieved a passage about simple interest. Combined exact matches across all four evaluation sets are 24/33. These are synthetic development samples and do not establish general retrieval quality.

### E5 query-prefix experiment (2026-12-12)

- Compared the same ONNX model with `query: ` for both queries and passages, against the existing `query: ` / `passage: ` encoding. The cutoff 0.875445 was selected exclusively from the initial calibration set, as the midpoint between the lowest relevant score (0.883465) and highest irrelevant score (0.867425). Held-out, extended, physics and finance sets were evaluated without adjusting that cutoff.
- Exact result-set matches by set were 8/8, 6/6, 4/7, 2/6 and 3/6 (23/33 total), versus 8/8, 5/6, 4/7, 2/6 and 5/6 (24/33) for the existing encoding. Relevant top-one after thresholding was 19/22 for both; unsupported-query rejection improved from 9/11 to 11/11. The alternative still missed relevant passages and included irrelevant results. The production encoding and cutoff remain unchanged. Further search quality work should use fresh independent cases rather than tuning these 33 development samples.

### Fresh domain evaluation (2026-12-12)

- Run the same local evaluator with `--fresh`. Sixteen new synthetic cases (biology and economics, eight each) were defined before running the unchanged production model and 0.85 cutoff.
- Exact result-set matches were 5/8 in biology and 4/8 in economics (9/16 overall). Relevant top-one was 8/10, and unsupported-query rejection was 5/6. Five supported cases included irrelevant passages or omitted relevant passages despite returning results, one supported case returned nothing, and one unsupported case returned results. The evaluator exits 1.
- Across the earlier 33 cases and these 16 additional cases, exact result-set accuracy is 33/49 (67.3%). The additional sample exposes subject-dependent false positives and misses; no model or threshold change is accepted. This is synthetic development evidence, not a blind external test or proof of educational effectiveness.

### Chrome semantic search smoke (2026-12-12)

- Run: `python tools/semantic_browser_smoke.py <local-onnx-directory>`. Chrome with the same local ONNX revision returned expected results for three synthetic English passages. The request contained only the selected saved material, excluded an unsaved draft, and switched correctly between subjects and learners. A simulated late response was discarded after changing scope; disabling the server model returned real HTTP 503 and cleared results. No external HTTP(S) request was observed in the browser context. This is a focused isolation and failure-handling check; the held-out Chinese relevance false positive remains open.

### Chrome dashboard smoke (2026-12-12)

- Run: `python tools/dashboard_browser_smoke.py`. Chrome with synthetic learners and subjects passed latest catalog outcome counts, regression, free-practice exclusion and scope switching. The historical evidence label is separate from the current catalog counts. This measures recorded outcomes, not educational effectiveness.

### Optional tutor API smoke (2026-12-12)

- Run: `python tools/tutor_browser_smoke.py` and `python -m unittest discover -s tools -p "test_tutor*.py"`. The Chrome smoke uses three mocked provider responses through the real loopback API and checks exact consent payload, default exclusion, current material opt-in, text-only rendering, consent reset and stale-response suppression after switching learner. No external browser requests were observed. Real provider connectivity and pedagogical scoring remain unassessed. The multi-turn extension retains up to four question/answer pairs in page memory. Chrome also checks exclusion by default, explicit inclusion in the exact preview and request, renewed consent, preservation of the latest answer while composing a follow-up, manual history clearing, and learner-scope isolation.

### Relative score filtering (2026-12-12)

- On the existing 49 cases, maximum gaps from the top score of unlimited, 0.015, 0.025 and 0.04 produced 33, 37, 36 and 34 exact matches. Top-one and unsupported rejection were unchanged. The 0.015 gap was fixed before evaluating 13 additional chemistry and statistics cases.
- Reproduce with the same evaluator and model revision using the default mode, `--held-out`, `--extended`, `--independent`, `--fresh` and `--relative-holdout`. The latter two new domains improved from 6/13 to 10/13 combined; supported top-one remained 9/9 and unsupported rejection 3/4.
- The adopted 0.015 gap retains the absolute 0.85 floor and five-result cap. Exact matches: calibration 8/8, held-out 6/6, extended 4/7, physics 3/6, finance 5/6, biology 7/8, economics 4/8, chemistry 5/6, statistics 5/7. Overall 47/62 (75.8%) versus 39/62 (62.9%) without relative filtering.
- The rule can omit a relevant lower-scoring passage, as seen in the extended evaporation case; unsupported false positives remain. This is synthetic development evidence, not external validation or a measure of educational effectiveness. Chrome scope and failure-handling smoke was repeated with the adopted rule and passed.

### Tutor diagnostic context

- Opt-in tutor previews include aggregate counts from matching attempted concepts, with regression priority and explicit rules for hinted versus independent evidence. Unselected catalog text and private answers are excluded. Chrome smoke also verified a real catalog attempt with one hint, opt-in/out, exact mock-provider payload, and exclusion of private answers and other scopes. This is a deterministic prompt improvement; human teaching-quality evaluation remains open.

### Qwen3 4B 離線產品提示詞實測（2026-12-12）

使用 Qwen3 4B GGUF Q4_K Medium（Ollama blob SHA256 `3e4cb14174460404e7a233e531675303b2fbf7749c02f91864fe311ab6344e4f`），llama.cpp b12843-918fe468d，沿用五案正式產品提示詞、CPU 離線及上述 192 token 上限。T1–T5 程序皆正常退出，但生成上限前僅輸出思考內容，未產出可供學習者評量的最終回答。T2 另以 `--reasoning off --reasoning-budget 0` 重測，仍僅輸出思考內容。 T2 再以聊天模板參數 `enable_thinking=false`（`LLAMA_ARG_CHAT_TEMPLATE_KWARGS`）及 384 token 上限補驗，程序退出碼 0；思考內容雖正確區分提示後答對與獨立掌握，但仍未結束思考或提出無提示變形題，無可評量的正式回答。停止此模型的重複調校。故本次執行設定下五案均無可評量答案；不據此推論模型在其他設定下的教學能力，也不採納為正式預設。後續評量需使用能輸出正式答案的模型／推論設定，並依既有規準與逐次同意進行；不再重複此配置的測試。
