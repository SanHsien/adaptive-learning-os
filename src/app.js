import { normalizeName, nextReviewDue, reviewQueue, evidenceLevel, externalTutorPrompt, conceptEvidence, diagnoseConcepts, dashboardEvidence } from './core.js';
import { bindStorageAccount, listLearners, listSubjects, getLearner, getSubject, addLearner, addSubject, saveMaterial, listMaterialVersions, listAttempts, addAttempt, exportScope, importIsolated, exportFullBackup, importFullBackup, FULL_BACKUP_MAX_BYTES, addConcept, addQuestion } from './storage.js';
import { parseMaterialFile, parseSubtitle, validateImageFile, validateMediaFile } from './material-import.js';
import { recognizeImage } from './ocr.js';
import { encryptBackup, decryptBackup, ENCRYPTED_BACKUP_SCHEMA, ENCRYPTED_BACKUP_MAX_BYTES } from './encrypted-backup.js';

import { createCloudSync } from './cloud-sync.js';
import { exportSyncScope, restoreSyncScope, bootstrapSyncScope } from './storage.js';

const $ = id => document.getElementById(id);
let learnerId = '';
let subjectId = '';
let renderedScope = '';
let snapshot = [];
let pendingMaterialSource = null;
let importGeneration = 0;
let subjectRefreshGeneration = 0;
let imagePreviewUrl = null;
let mediaPreviewUrl = null;
let pendingImageFile = null;
let pendingMediaFile = null;
let activeImportController = null;
let activeTranscription = null;
let semanticController = null;

function resetSemanticSearch() {
  semanticController?.abort();
  semanticController = null;
  $("semanticQuery").value = "";
  $("semanticResults").replaceChildren();
  $("semanticStatus").textContent = "";
  $("semanticSubmit").disabled = false;
}

function cancelImport() {
  activeTranscription?.cancel();
  activeTranscription = null;
  if (document.getElementById('runTranscription')) $('runTranscription').disabled = false;
  activeImportController?.abort();
  activeImportController = null;
}

function createPreviewUrl(file, type) {
  const url = URL.createObjectURL(new Blob([file], {type}));
  if (!url.startsWith('blob:')) {
    URL.revokeObjectURL(url);
    throw new Error('Invalid preview URL');
  }
  return url;
}

function clearImagePreview() {
  pendingImageFile = null;
  if (imagePreviewUrl) URL.revokeObjectURL(imagePreviewUrl);
  imagePreviewUrl = null;
  $('imagePreview').removeAttribute('src');
  $('imagePanel').hidden = true;
}

function clearMediaPreview() {
  pendingMediaFile = null;
  if (mediaPreviewUrl) URL.revokeObjectURL(mediaPreviewUrl);
  mediaPreviewUrl = null;
  $('mediaPreview').pause();
  $('mediaPreview').removeAttribute('src');
  $('mediaPreview').load();
  $('mediaPreviewError').hidden = true;
  $('mediaPanel').hidden = true;
}

function notify(message, isError = false) {
  $('message').textContent = message;
  $('message').style.color = isError ? '#a43f2d' : '#286747';
}

async function safe(action) {
  try { await action(); } catch (err) {
    if (err?.name !== 'AbortError') notify(err?.message || '操作失敗', true);
  }
}

function setOptions(select, items, placeholder) {
  select.replaceChildren();
  select.add(new Option(placeholder, ''));
  for (const item of items) select.add(new Option(item.name, item.id));
}

async function refreshLearners(selectId = learnerId) {
  const learners = await listLearners();
  setOptions($('learner'), learners, '請選擇學習者');
  $('learner').value = learners.some(l => l.id === selectId) ? selectId : '';
  learnerId = $('learner').value;
  await refreshSubjects();
}

async function refreshSubjects(selectId = subjectId) {
  const generation = ++subjectRefreshGeneration;
  const requestedLearner = learnerId;
  const available = Boolean(requestedLearner);
  $('subject').disabled = !available;
  $('subjectName').disabled = !available;
  $('addSubject').querySelector('button').disabled = !available;
  const subjects = available ? await listSubjects(requestedLearner) : [];
  if (generation !== subjectRefreshGeneration || requestedLearner !== learnerId) return;
  setOptions($('subject'), subjects, available ? '請選擇科目' : '請先選擇學習者');
  $('subject').value = subjects.some(s => s.id === selectId) ? selectId : '';
  subjectId = $('subject').value;
  await refreshWorkspace();
}

async function refreshWorkspace() {
  if (cloudScopeKey !== JSON.stringify([learnerId, subjectId]) || !cloudSubmitted) resetCloudSync();
  resetTutorPreview();
  resetSemanticSearch();
  importGeneration++;
  cancelImport();
  clearImagePreview();
  clearMediaPreview();
  // The active pair is always captured before asynchronous reads.
  const requestedLearner = learnerId;
  const requestedSubject = subjectId;
  $('workspace').hidden = true;
  const scope = JSON.stringify([requestedLearner, requestedSubject]);
  if (scope !== renderedScope) {
    clearTutorHistory();
    $('tutorQuestion').value = '';
    $('tutorMaterial').checked = false;
    $('tutorAttempts').checked = false;
    resetAttempt();
    $('conceptForm').reset();
    $('questionForm').reset();
    renderedScope = scope;
  }
  snapshot = [];
  pendingMaterialSource = null;
  $('materialFile').value = '';
  $('materialOrigin').textContent = '';
  if (!requestedLearner || !requestedSubject) return;
  const [learner, subject, attempts, versions] = await Promise.all([
    getLearner(requestedLearner), getSubject(requestedSubject), listAttempts(requestedLearner, requestedSubject), listMaterialVersions(requestedLearner, requestedSubject)
  ]);
  if (requestedLearner !== learnerId || requestedSubject !== subjectId) return;
  if (!learner || !subject || subject.learnerId !== learner.id) throw new Error('學習空間驗證失敗');
  snapshot = attempts;
  renderCatalog(subject, attempts);
  $('contextTitle').textContent = `${learner.name} / ${subject.name}`;
  $('material').value = subject.material || '';
  $('materialOrigin').textContent = subject.materialSource ? `來源：${subject.materialSource.name} · 版本 ${subject.materialVersion || 0}` : `手動教材 · 版本 ${subject.materialVersion || 0}`;
  const history = $('materialVersions');
  history.replaceChildren();
  for (const entry of versions.slice().reverse()) {
    const option = new Option(`v${entry.version} · ${new Date(entry.createdAt).toLocaleString('zh-TW')} · ${entry.source?.name || '手動教材'}`, String(entry.version));
    history.add(option);
  }
  history.selectedIndex = 0;
  $('total').textContent = attempts.length;
  $('mastery').textContent = evidenceLevel(attempts);
  const queue = reviewQueue(attempts);
  $('due').textContent = queue.due.length;
  const dashboard = dashboardEvidence(subject.questions || [], attempts);
  for (const [key, count] of Object.entries(dashboard)) {
    $('dashboard-' + key).textContent = count;
  }
  for (const [id, items] of [['reviewQueue', queue.due], ['mistakeQueue', queue.mistakes]]) {
    const list = $(id);
    list.replaceChildren();
    if (!items.length) {
      const li = document.createElement('li');
      li.textContent = '目前沒有項目。';
      list.append(li);
    }
    for (const item of items) {
      const li = document.createElement('li');
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = item.question;
      button.addEventListener('click', () => {
        selectQuestion(item);
      });
      li.append(button);
      list.append(li);
    }
  }
  const attemptHistory = $('history');
  attemptHistory.replaceChildren();
  if (!attempts.length) {
    const li = document.createElement('li'); li.className = 'muted'; li.textContent = '尚無作答紀錄。'; attemptHistory.append(li);
  }
  for (const a of [...attempts].reverse().slice(0, 30)) {
    const li = document.createElement('li');
    const label = document.createElement('strong');
    label.textContent = `${a.result === 'correct' ? '答對' : '需補強'} · ${a.question}`;
    const small = document.createElement('small');
    small.textContent = `${a.kind === 'transfer' ? '變形應用' : '獨立回憶'} · 教材 v${a.materialVersion ?? '?'} · 提示 ${a.hints} 次 · ${new Date(a.createdAt).toLocaleDateString('zh-TW')}${a.reviewDue ? ' · 下次複習 ' + new Date(a.reviewDue).toLocaleDateString('zh-TW') : ''}`;
    li.append(label, small); attemptHistory.append(li);
  }
  $('workspace').hidden = false;
}

function resetAttempt() {
  $('attemptForm').reset();
  $('selectedQuestionId').value = '';
  $('question').readOnly = false;
  $('kind').disabled = false;
}

function selectQuestion(item) {
  resetAttempt();
  $('selectedQuestionId').value = item.questionId || (item.conceptId ? item.id : '') || '';
  $('question').value = item.question;
  $('kind').value = item.kind;
  $('question').readOnly = Boolean($('selectedQuestionId').value);
  $('kind').disabled = Boolean($('selectedQuestionId').value);
  $('answer').focus();
}

$('clearQuestion').addEventListener('click', resetAttempt);

function renderCatalog(subject, attempts) {
  const concepts = subject.concepts || [];
  const questions = subject.questions || [];
  setOptions($('conceptChoice'), concepts, '選擇知識點');
  $('conceptEvidence').replaceChildren();
  $('questionBank').replaceChildren();
  for (const concept of concepts) {
    const evidence = conceptEvidence(concept.id, questions, attempts);
    const li = document.createElement('li');
    li.textContent = concept.name + '：題數 ' + evidence.total + '，已練 ' + evidence.attempted +
      '，無提示答對 ' + evidence.independent + '，變形應用 ' + evidence.transfer + '，待補強 ' + evidence.needsPractice;
    $('conceptEvidence').append(li);
  }
  const dashboard = $('diagnosis');
  dashboard.replaceChildren();
  const labels = { unknown: '待驗證', incorrect: '答錯待補強', hinted: '提示後答對',
    regression: '近期退步', recall: '獨立回憶', transfer: '遷移應用' };
  if (!concepts.length) dashboard.textContent = '新增知識點及題目後，即可取得學習診斷。';
  for (const diagnosis of diagnoseConcepts(concepts, questions, attempts)) {
    const li = document.createElement('li');
    const label = document.createElement('strong');
    const concept = concepts.find(c => c.id === diagnosis.conceptId);
    label.textContent = concept.name + '：' + labels[diagnosis.state] +
      '（已練 ' + diagnosis.attempted + '/' + diagnosis.total + '）';
    li.append(label);
    if (diagnosis.nextQuestion) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = '建議練習：' + diagnosis.nextQuestion.question;
      button.addEventListener('click', () => selectQuestion(diagnosis.nextQuestion));
      li.append(button);
    } else if (!diagnosis.total) {
      li.append(document.createTextNode(' · 請先新增題目'));
    } else {
      li.append(document.createTextNode(' · 依複習日期練習'));
    }
    dashboard.append(li);
  }
  for (const question of questions) {
    const li = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = question.question;
    button.addEventListener('click', () => selectQuestion(question));
    li.append(button);
    $('questionBank').append(li);
  }
}

$('conceptForm').addEventListener('submit', event => {
  event.preventDefault();
  safe(async () => {
    const owner = learnerId, course = subjectId;
    await addConcept(owner, course, $('conceptName').value);
    if (owner === learnerId && course === subjectId) {
      $('conceptForm').reset();
      await refreshWorkspace();
    }
  });
});

$('questionForm').addEventListener('submit', event => {
  event.preventDefault();
  safe(async () => {
    const owner = learnerId, course = subjectId;
    await addQuestion(owner, course, $('conceptChoice').value, $('bankQuestion').value, $('bankKind').value);
    if (owner === learnerId && course === subjectId) {
      $('questionForm').reset();
      await refreshWorkspace();
    }
  });
});

function download(filename, content) {
  const blob = new Blob([content], { type: 'application/json;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

$('addLearner').addEventListener('submit', event => { event.preventDefault(); safe(async () => {
  const learner = await addLearner(normalizeName($('learnerName').value, '學習者名稱'));
  $('learnerName').value = '';
  subjectId = '';
  await refreshLearners(learner.id);
  notify('已新增獨立的學習者空間。');
}); });

$('learner').addEventListener('change', () => safe(async () => {
  resetCloudSync();
  resetTutorPreview();
  resetSemanticSearch();
  learnerId = $('learner').value;
  subjectId = '';
  await refreshSubjects('');
}));

$('addSubject').addEventListener('submit', event => { event.preventDefault(); safe(async () => {
  const activeLearner = learnerId;
  if (!activeLearner) throw new Error('請先選擇學習者');
  const subject = await addSubject(activeLearner, normalizeName($('subjectName').value, '科目名稱'));
  $('subjectName').value = '';
  if (activeLearner === learnerId) await refreshSubjects(subject.id);
  notify('已新增獨立科目。');
}); });

$('subject').addEventListener('change', () => safe(async () => {
  subjectId = $('subject').value;
  await refreshWorkspace();
}));

$('materialForm').addEventListener('submit', event => { event.preventDefault(); safe(async () => {
  const owner = learnerId, course = subjectId;
  if (pendingMaterialSource && /^(audio|video)\//.test(pendingMaterialSource.type) && !$('material').value.trim()) throw new Error('影音尚無逐字稿，請先輸入內容再儲存');
  await saveMaterial(owner, course, $('material').value, pendingMaterialSource);
  if (owner === learnerId && course === subjectId) { pendingMaterialSource = null; await refreshWorkspace(); notify('這個科目的教材已儲存。'); }
}); });

$('materialFile').addEventListener('change', event => safe(async () => {
  cancelImport();
  const file = event.target.files?.[0];
  if (!file) return;
  const controller = new AbortController();
  activeImportController = controller;
  const owner = learnerId, course = subjectId;
  const generation = ++importGeneration;
  try {
  if (/\.(png|jpe?g|webp)$/i.test(file.name)) {
    const source = await validateImageFile(file);
    if (owner !== learnerId || course !== subjectId || generation !== importGeneration) throw new Error('教材選擇已變更，請重新選擇圖片');
    clearImagePreview();
    clearMediaPreview();
    imagePreviewUrl = createPreviewUrl(file, source.type);
    $('imagePreview').setAttribute('src', imagePreviewUrl);
    $('imagePanel').hidden = false;
    pendingMaterialSource = source;
    pendingImageFile = file;
    $('runOcr').disabled = false;
    $('material').value = '';
    $('materialOrigin').textContent = `圖片來源：${source.name}（請人工辨識並輸入文字，再按儲存教材）`;
    notify('圖片可按「本機 OCR 辨識」或手動輸入；確認內容後才儲存。');
    return;
  }
  if (/\.(mp3|wav|m4a|mp4|webm)$/i.test(file.name)) {
    const source = await validateMediaFile(file);
    if (owner !== learnerId || course !== subjectId || generation !== importGeneration) throw new Error('學習空間已切換，請重新選擇影音');
    clearImagePreview();
    clearMediaPreview();
    mediaPreviewUrl = createPreviewUrl(file, source.type);
    const preview = document.createElement(source.type.startsWith('audio/') ? 'audio' : 'video');
    preview.id = 'mediaPreview';
    preview.controls = true;
    preview.preload = 'metadata';
    preview.style.maxWidth = '100%';
    if (preview.tagName === 'VIDEO') {
      preview.playsInline = true;
      preview.style.maxHeight = '300px';
    }
    preview.setAttribute('aria-label', source.name);
    preview.addEventListener('error', handleMediaPreviewError);
    $('mediaPreview').replaceWith(preview);
    $('mediaPanel').hidden = false;
    pendingMaterialSource = source;
    pendingMediaFile = file;
    preview.src = mediaPreviewUrl;
    $('material').value = '';
    $('materialOrigin').textContent = `影音來源：${source.name}（尚無逐字稿；可手動輸入或另行匯入文字逐字稿）`;
    notify('影音僅暫時播放。可按「本機一鍵轉錄」或自行輸入逐字稿，完成後請校對。');
    return;
  }
  const {content, source} = await parseMaterialFile(file, controller.signal);
  if (owner !== learnerId || course !== subjectId || generation !== importGeneration) throw new Error('教材選擇已變更，請重新選擇檔案');
  pendingMaterialSource = source;
  clearImagePreview();
  clearMediaPreview();
  $('material').value = content;
  $('materialOrigin').textContent = `待確認檔案：${file.name}（按「儲存教材」才會覆蓋目前教材）`;
  notify('檔案內容已載入預覽；確認後請按儲存教材。');
  } finally {
    if (activeImportController === controller) activeImportController = null;
  }
}));

const mediaPreviewError = document.createElement('p');
mediaPreviewError.id = 'mediaPreviewError';
mediaPreviewError.setAttribute('role', 'status');
mediaPreviewError.hidden = true;
mediaPreviewError.textContent = '此瀏覽器無法預覽目前影音。仍可使用本機一鍵轉錄或手動輸入逐字稿。';
$('mediaPanel').append(mediaPreviewError);
function handleMediaPreviewError(event) {
  const preview = event.currentTarget;
  if (preview === $('mediaPreview') && mediaPreviewUrl && pendingMediaFile && !$('mediaPanel').hidden &&
      preview.getAttribute('src') === mediaPreviewUrl && preview.error) {
    mediaPreviewError.hidden = false;
  }
}

const transcriptionButton = document.createElement('button');
transcriptionButton.id = 'runTranscription';
transcriptionButton.type = 'button';
transcriptionButton.className = 'button secondary';
transcriptionButton.textContent = '本機一鍵轉錄（需啟動本機服務）';
$('mediaPanel').append(transcriptionButton);
$('mediaPanel').querySelector('p').textContent = '影音僅供本次播放，不永久保存原始檔。啟動本機 Python 服務後可按「本機一鍵轉錄」；完成後請校對再儲存。';

$('runTranscription').addEventListener('click', () => safe(async () => {
  if (activeTranscription) return;
  const file = pendingMediaFile;
  if (!file || !learnerId || !subjectId) throw new Error('請先選擇影音教材及學習空間');
  const owner = learnerId, course = subjectId, generation = importGeneration;
  const controller = new AbortController();
  const jobId = crypto.randomUUID();
  let token = null;
  const cancel = () => {
    controller.abort();
    if (token) fetch('/api/transcribe', {method: 'DELETE', headers: {'X-Local-Token': token, 'X-Job-ID': jobId}}).catch(() => {});
  };
  activeTranscription = {cancel};
  $('runTranscription').disabled = true;
  notify('正在本機轉錄影音；切換學習空間會取消任務。');
  try {
    const session = await fetch('/api/session', {signal: controller.signal});
    if (!session.ok) throw new Error('請改用 python tools/local_server.py 啟動本機轉錄網站');
    token = (await session.json()).token;
    controller.signal.throwIfAborted();
    const response = await fetch('/api/transcribe', {
      method: 'POST', signal: controller.signal, body: file,
      headers: {'Content-Type': 'application/octet-stream', 'X-Local-Token': token,
        'X-Job-ID': jobId, 'X-Media-Extension': `.${file.name.toLowerCase().split('.').pop()}`}
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || '轉錄失敗');
    const content = parseSubtitle(result.srt, 'srt');
    if (content.length > 100000) throw new Error('逐字稿超過教材字數上限，請拆分影音');
    if (controller.signal.aborted || owner !== learnerId || course !== subjectId || generation !== importGeneration || file !== pendingMediaFile) return;
    $('material').value = content;
    $('materialOrigin').textContent = `本機轉錄待校對：${file.name}（按儲存教材才會寫入）`;
    notify('本機轉錄完成。請人工校對，再按「儲存教材」。');
  } finally {
    if (activeTranscription?.cancel === cancel) {
      activeTranscription = null;
      $('runTranscription').disabled = false;
    }
  }
}));

$('runOcr').addEventListener('click', () => safe(async () => {
  if (!pendingImageFile) throw new Error('請先選擇圖片');
  const owner = learnerId, course = subjectId, generation = importGeneration;
  const file = pendingImageFile;
  cancelImport();
  const controller = new AbortController();
  activeImportController = controller;
  $('runOcr').disabled = true;
  notify('正在本機辨識繁體中文；辨識結果須人工檢查。');
  try {
    const text = await recognizeImage(file, controller.signal);
    if (controller.signal.aborted || owner !== learnerId || course !== subjectId || generation !== importGeneration || file !== pendingImageFile) {
      throw new Error('學習空間或教材已切換，OCR 結果已捨棄');
    }
    $('material').value = text;
    $('materialOrigin').textContent = `OCR 待確認：${file.name}（請校對文字後按儲存）`;
    notify('OCR 完成，請檢查及修正文字，再按「儲存教材」。');
  } finally {
    if (activeImportController === controller) activeImportController = null;
    if (activeImportController === null && pendingImageFile === file) $('runOcr').disabled = false;
  }
}));

$('material').addEventListener('input', () => {
  // Corrections to OCR, media transcripts and imported subtitle cues retain provenance.
  if (pendingMaterialSource && !/^(image|audio|video)\//.test(pendingMaterialSource.type)
      && !['application/x-subrip', 'text/vtt'].includes(pendingMaterialSource.type)) {
    pendingMaterialSource = null;
    $('materialOrigin').textContent = '已編輯檔案內容，將以手動教材儲存。';
  }
});

$('viewMaterialVersion').addEventListener('click', () => safe(async () => {
  const owner = learnerId, course = subjectId;
  const selected = Number($('materialVersions').value);
  const versions = await listMaterialVersions(owner, course);
  if (owner !== learnerId || course !== subjectId) throw new Error('學習空間已切換');
  const entry = versions.find(item => item.version === selected);
  if (!entry) throw new Error('找不到指定教材版本');
  $('material').value = entry.content;
  pendingMaterialSource = null;
  $('materialOrigin').textContent = `正在預覽舊版 v${selected}（按儲存會產生新版本，並不覆寫歷程）`;
  notify(`已載入 v${selected} 文字供查閱；只有按儲存才會產生新版本。`);
}));

$('attemptForm').addEventListener('submit', event => { event.preventDefault(); safe(async () => {
  const owner = learnerId, course = subjectId;
  const result = event.submitter?.value;
  if (!['correct', 'incorrect'].includes(result)) throw new Error('請選擇答題結果');
  const question = $('question').value.trim(), answer = $('answer').value.trim();
  const hints = Number($('hints').value), kind = $('kind').value;
  if (!question || !answer || !Number.isInteger(hints) || hints < 0 || hints > 99 || !['recall','transfer'].includes(kind)) throw new Error('請填寫有效的練習資料');
  const current = { question, answer, kind, hints, result, ...($("selectedQuestionId").value ? {questionId: $("selectedQuestionId").value} : {}) };
  const prior = await listAttempts(owner, course);
  await addAttempt(owner, course, { ...current, reviewDue: nextReviewDue(prior, current) });
  if (owner === learnerId && course === subjectId) {
    resetAttempt(); await refreshWorkspace(); notify('已儲存作答與複習日期。');
  }
}); });

$('semanticForm').addEventListener('submit', async event => {
  event.preventDefault();
  semanticController?.abort();
  const controller = new AbortController();
  semanticController = controller;
  const owner = learnerId, course = subjectId;
  const current = () => semanticController === controller && owner === learnerId && course === subjectId;
  const status = $('semanticStatus');
  $('semanticResults').replaceChildren();
  $('semanticSubmit').disabled = true;
  status.textContent = '搜尋中…';
  try {
    if (location.hostname !== '127.0.0.1' || location.protocol !== 'http:') throw new Error('請使用本機服務啟動語意搜尋。');
    const query = $('semanticQuery').value.trim();
    if (!query || query.length > 500) throw new Error('請輸入有效搜尋內容。');
    const subject = await getSubject(course);
    if (!current()) return;
    if (!subject || subject.learnerId !== owner) throw new Error('學習空間驗證失敗');
    const material = subject.material || '';
    if (!material.trim()) throw new Error('請先儲存教材。');
    if (material.length > 100000) throw new Error('教材超出語意搜尋上限。');
    const session = await fetch('/api/session', {signal: controller.signal});
    if (!session.ok) throw new Error('本機語意搜尋服務無法使用。');
    const {token} = await session.json();
    if (!current()) return;
    const response = await fetch('/api/semantic-search', {
      method: 'POST', signal: controller.signal,
      headers: {'Content-Type': 'application/json', 'X-Local-Token': token},
      body: JSON.stringify({query, material})
    });
    if (!response.ok) throw new Error(response.status === 503 ? '本機語意模型未啟用或推論失敗。' : '語意搜尋失敗。');
    const {results} = await response.json();
    if (!current()) return;
    for (const result of results) {
      const item = document.createElement('li');
      item.textContent = result.text;
      $('semanticResults').append(item);
    }
    status.textContent = `教材版本 ${subject.materialVersion || 0}：${results.length ? `找到 ${results.length} 段` : '無符合門檻的段落'}`;
  } catch (error) {
    if (current() && error.name !== 'AbortError') status.textContent = error.message || '搜尋失敗。';
  } finally {
    if (current()) {
      semanticController = null;
      $('semanticSubmit').disabled = false;
    }
  }
});

let tutorPreviewGeneration = 0;
let tutorPreviewScope = null;
let tutorController = null;
let tutorHistory = [];

function clearTutorHistory() {
  tutorHistory = [];
  $('tutorHistoryConsent').checked = false;
  renderTutorHistory();
  $('tutorAnswer').textContent = '';
}

function renderTutorHistory() {
  $('tutorHistoryConsent').disabled = tutorHistory.length === 0;
  $('clearTutorHistory').disabled = tutorHistory.length === 0;
  const history = $('tutorHistory');
  history.replaceChildren();
  for (const turn of tutorHistory.slice(0, -1)) {
    const item = document.createElement('pre');
    item.style.whiteSpace = 'pre-wrap';
    item.textContent = '提問：' + turn.question + '\n回覆：' + turn.answer;
    history.append(item);
  }
}
const tutorProviderIds = {ChatGPT: 'openai', Gemini: 'google', Claude: 'anthropic'};

function resetTutorPreview() {
  tutorPreviewGeneration++;
  tutorPreviewScope = null;
  $('tutorPreview').value = '';
  $('tutorConsent').checked = false;
  $('tutorConsent').disabled = true;
  $('copyPrompt').disabled = true;
  tutorController?.abort();
  tutorController = null;
  $('sendTutor').disabled = true;
  $('cancelTutor').disabled = true;
  $('tutorStatus').textContent = '';
}

for (const id of ['tutorProvider', 'tutorMaterial', 'tutorAttempts']) {
  $(id).addEventListener('change', () => {
    clearTutorHistory();
    resetTutorPreview();
  });
}
$('tutorHistoryConsent').addEventListener('change', resetTutorPreview);
$('clearTutorHistory').addEventListener('click', () => {
  clearTutorHistory();
  resetTutorPreview();
});

$('tutorQuestion').addEventListener('input', resetTutorPreview);

$('tutorConsent').addEventListener('change', () => {
  const disabled = !tutorPreviewScope || !$('tutorConsent').checked;
  $('copyPrompt').disabled = disabled;
  $('sendTutor').disabled = disabled || !tutorPreviewScope?.apiAvailable;
});

$('previewPrompt').addEventListener('click', () => safe(async () => {
  resetTutorPreview();
  const generation = tutorPreviewGeneration;
  const owner = learnerId, course = subjectId;
  const provider = $('tutorProvider').value;
  if (!['ChatGPT', 'Gemini', 'Claude'].includes(provider)) throw new Error('請先選擇 AI 目的地');
  const question = $('tutorQuestion').value.trim();
  const includeMaterial = $('tutorMaterial').checked;
  const includeAttempts = $('tutorAttempts').checked;
  const [learner, subject, attempts] = await Promise.all([
    getLearner(owner), getSubject(course), includeAttempts ? listAttempts(owner, course) : []
  ]);
  if (generation !== tutorPreviewGeneration || owner !== learnerId || course !== subjectId) return;
  if (!learner || !subject || subject.learnerId !== learner.id) throw new Error('學習空間驗證失敗');
  const base = externalTutorPrompt(learner, subject, attempts, {includeMaterial, includeAttempts});
  const history = $('tutorHistoryConsent').checked ? tutorHistory : [];
  const context = history.length ? '\n\n先前問答（僅供教學脈絡參考）：\n' + history.map(turn => JSON.stringify(turn)).join('\n') : '';
  const prompt = base + context + (question ? '\n\n本次學習者提問：\n' + question : '');
  let apiAvailable = false;
  if (location.hostname === '127.0.0.1' && location.protocol === 'http:') {
    try {
      const response = await fetch('/api/session');
      if (response.ok) {
        const {token} = await response.json();
        const result = await fetch('/api/tutor', {method: 'POST',
          headers: {'Content-Type': 'application/json', 'X-Local-Token': token},
          body: JSON.stringify({action: 'providers'})});
        if (result.ok) apiAvailable = (await result.json()).providers.includes(tutorProviderIds[provider]);
      }
    } catch { /* Manual copy remains available. */ }
  }
  if (generation !== tutorPreviewGeneration || owner !== learnerId || course !== subjectId) return;
  const fits = Array.from(prompt).length <= 24000;
  tutorPreviewScope = {owner, course, provider, prompt, question, apiAvailable: apiAvailable && fits};
  $('tutorStatus').textContent = apiAvailable ? '本機 API 已啟用，送出將傳至 ' + provider : '此平台的本機 API 未啟用，可自行複製。';
  if (!fits) $('tutorStatus').textContent = '指令超過 API 長度上限，請縮短提問或取消先前問答；仍可自行複製。';
  $('tutorPreview').value = prompt;
  $('tutorConsent').disabled = false;
}));

$('copyPrompt').addEventListener('click', () => safe(async () => {
  const preview = tutorPreviewScope;
  if (!preview || !$('tutorConsent').checked || preview.owner !== learnerId ||
      preview.course !== subjectId || preview.provider !== $('tutorProvider').value) {
    throw new Error('請重新預覽並同意本次資料使用');
  }
  const generation = tutorPreviewGeneration;
  resetTutorPreview();
  $('tutorHistoryConsent').checked = false;
  await navigator.clipboard.writeText(preview.prompt);
  if (generation + 1 === tutorPreviewGeneration) notify('已複製指令，請自行貼到 ' + preview.provider + '。');
}));

$('cancelTutor').addEventListener('click', () => {
  resetTutorPreview();
  $('tutorStatus').textContent = '已取消等待；已傳出的資料無法撤回。';
});

$('sendTutor').addEventListener('click', async () => {
  const preview = tutorPreviewScope;
  if (!preview?.apiAvailable || !$('tutorConsent').checked ||
      preview.owner !== learnerId || preview.course !== subjectId ||
      preview.provider !== $('tutorProvider').value || $('tutorPreview').value !== preview.prompt) return;
  resetTutorPreview();
  $('tutorHistoryConsent').checked = false;
  const controller = new AbortController();
  tutorController = controller;
  const current = () => tutorController === controller && preview.owner === learnerId && preview.course === subjectId;
  $('cancelTutor').disabled = false;
  $('tutorStatus').textContent = '等待 AI 回覆…';
  try {
    const session = await fetch('/api/session', {signal: controller.signal});
    if (!session.ok) throw new Error('本機工作階段無法使用。');
    const {token} = await session.json();
    if (!current()) return;
    const response = await fetch('/api/tutor', {method: 'POST', signal: controller.signal,
      headers: {'Content-Type': 'application/json', 'X-Local-Token': token},
      body: JSON.stringify({provider: tutorProviderIds[preview.provider], prompt: preview.prompt, consent: true})});
    if (!response.ok) throw new Error('家教 API 無法完成本次請求。');
    const {answer} = await response.json();
    if (!current()) return;
    tutorHistory = [...tutorHistory, {question: preview.question, answer}].slice(-4);
    renderTutorHistory();
    $('tutorHistoryConsent').checked = false;
    $('tutorAnswer').textContent = answer;
    $('tutorStatus').textContent = '已收到回覆。AI 內容仍需查證。';
  } catch (error) {
    if (current() && error.name !== 'AbortError') $('tutorStatus').textContent = '家教 API 無法完成本次請求。';
  } finally {
    if (current()) {
      tutorController = null;
      $('cancelTutor').disabled = true;
    }
  }
});

$('export').addEventListener('click', () => safe(async () => {
  const backup = await exportScope(learnerId, subjectId);
  download(`learning-${new Date().toISOString().slice(0,10)}.json`, JSON.stringify(backup, null, 2));
  notify('已匯出目前科目資料，請妥善保存備份。');
}));

let fullBackupBusy = false;

function requestBackupPassword(exporting) {
  const dialog = $('backupDialog');
  const form = $('backupPasswordForm');
  const input = $('backupPassword');
  const confirmation = $('backupConfirm');
  const error = $('backupPasswordError');
  $('backupDialogTitle').textContent = exporting ? '設定加密備份密碼（至少 12 字元）' : '輸入備份密碼';
  $('backupConfirmField').hidden = !exporting;
  input.autocomplete = exporting ? 'new-password' : 'current-password';
  confirmation.required = exporting;
  error.textContent = '';
  form.reset();
  return new Promise(resolve => {
    let password = null;
    function submit(event) {
      event.preventDefault();
      if (exporting && (input.value.length < 12 || input.value !== confirmation.value)) {
        error.textContent = '密碼須至少 12 字元，且兩次輸入一致。';
        return;
      }
      password = input.value;
      dialog.close();
    }
    function cancel() { dialog.close(); }
    form.addEventListener('submit', submit);
    $('backupCancel').addEventListener('click', cancel);
    dialog.addEventListener('close', () => {
      form.removeEventListener('submit', submit);
      $('backupCancel').removeEventListener('click', cancel);
      form.reset();
      resolve(password);
    }, { once: true });
    dialog.showModal();
    input.focus();
  });
}

async function withFullBackup(action) {
  if (fullBackupBusy) return;
  fullBackupBusy = true;
  for (const id of ['exportFull', 'exportEncrypted', 'importFullFile']) $(id).disabled = true;
  try { await safe(action); }
  finally {
    fullBackupBusy = false;
    for (const id of ['exportFull', 'exportEncrypted', 'importFullFile']) $(id).disabled = false;
  }
}

$('exportFull').addEventListener('click', () => withFullBackup(async () => {
  const backup = await exportFullBackup();
  download(`learnforge-full-${new Date().toISOString().slice(0,10)}.json`, JSON.stringify(backup));
  notify('已匯出所有學習者資料，請妥善保存未加密的備份。');
}));

$('exportEncrypted').addEventListener('click', () => withFullBackup(async () => {
  const password = await requestBackupPassword(true);
  if (password === null) return;
  const envelope = await encryptBackup(await exportFullBackup(), password);
  download(`learnforge-encrypted-${new Date().toISOString().slice(0,10)}.json`, JSON.stringify(envelope));
  notify('已匯出加密備份，請另外妥善保管密碼。');
}));

$('importFullFile').addEventListener('change', event => {
  const file = event.target.files?.[0];
  event.target.value = '';
  if (!file) return;
  return withFullBackup(async () => {
    if (file.size > ENCRYPTED_BACKUP_MAX_BYTES) throw new Error('完整備份檔案超過上限');
    let backup = JSON.parse(await file.text());
    if (backup?.schema === ENCRYPTED_BACKUP_SCHEMA) {
      const password = await requestBackupPassword(false);
      if (password === null) return;
      backup = await decryptBackup(backup, password);
    } else if (file.size > FULL_BACKUP_MAX_BYTES) {
      throw new Error('完整備份檔案上限為 32 MB');
    }
    const groups = await importFullBackup(backup);
    if (groups.length) {
      subjectId = groups[0].subjects[0]?.id || '';
      await refreshLearners(groups[0].learner.id);
    }
    notify(`完整匯入成功：已新增 ${groups.length} 位學習者，原紀錄不受影響。`);
  });
});

$('importFile').addEventListener('change', event => safe(async () => {
  const file = event.target.files?.[0];
  if (!file) return;
  try {
    if (file.size > 4 * 1024 * 1024) throw new Error('備份檔案上限為 4 MB');
    const backup = JSON.parse(await file.text());
    const { learner, subject } = await importIsolated(backup);
    subjectId = subject.id;
    await refreshLearners(learner.id);
    notify('匯入成功：已建立全新學習者與科目，原紀錄不受影響。');
  } finally { event.target.value = ''; }
}));

let cloudGeneration = 0;
let cloudClient = null;
let cloudBusy = false;
let cloudReady = false;
let cloudScopeSession = null;
let cloudScopeKey = null;
let cloudSubmitted = false;
let cloudRestorePreview = null;

function resetCloudSync() {
  cloudGeneration++;
  cloudClient = null;
  cloudBusy = false;
  cloudReady = false;
  cloudScopeSession = null;
  cloudScopeKey = null;
  cloudSubmitted = false;
  cloudRestorePreview = null;
  $('cloudRestoreConsent').checked = false;
  $('cloudHousehold').replaceChildren(new Option('請先讀取授權家庭', ''));
  $('cloudHousehold').disabled = true;
  $('cloudRemote').value = '';
  $('cloudPreview').value = '';
  $('cloudConsent').checked = false;
  $('cloudStatus').textContent = '';
  updateCloudControls();
}

function updateCloudControls() {
  $('cloudLoad').disabled = cloudBusy || cloudReady;
  $('cloudHousehold').disabled = cloudBusy || cloudReady || $('cloudHousehold').options.length < 2;
  $('cloudPreviewButton').disabled = cloudBusy || cloudReady || !$('cloudHousehold').value;
  $('cloudConsent').disabled = cloudBusy || !cloudReady;
  $('cloudSubmit').disabled = cloudBusy || !cloudReady || !$('cloudConsent').checked;
  $('cloudDiscard').disabled = cloudBusy;
  $('cloudRestoreConsent').disabled = cloudBusy || cloudSubmitted || !cloudRestorePreview;
  $('cloudRestore').disabled = $('cloudRestoreConsent').disabled || !$('cloudRestoreConsent').checked;
}

async function cloudAction(action) {
  if (!cloudMode || accountLocked || !boundAccount) return;
  if (cloudBusy) return;
  const generation = cloudGeneration;
  const current = () => !accountLocked && generation === cloudGeneration;
  cloudBusy = true;
  updateCloudControls();
  try {
    if (await checkAccount() && current()) await action(current);
  } catch {
    if (!await checkAccount()) return;
    if (current()) $('cloudStatus').textContent = cloudReady
      ? '送出結果未確認。可重送原操作，或清除並重新取得快照。'
      : '無法取得同步資料。請確認登入及服務狀態。';
  } finally {
    if (current()) {
      cloudBusy = false;
      updateCloudControls();
    }
  }
}

async function readCloudScopeSession() {
  const response = await fetch('/auth/csrf', {credentials: 'same-origin', redirect: 'error', cache: 'no-store'});
  if (!response.ok) throw new Error('Session unavailable');
  const {csrfToken} = await response.json();
  if (typeof csrfToken !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(csrfToken)) throw new Error('Invalid session');
  if (boundSession && (accountLocked || csrfToken !== boundSession)) {
    lockAccount('登入狀態已變更，請重新登入。');
    throw new Error('Session changed');
  }
  return csrfToken;
}

$('cloudLoad').addEventListener('click', () => cloudAction(async current => {
  const owner = learnerId;
  const course = subjectId;
  $('cloudHousehold').replaceChildren(new Option('請選擇授權家庭', ''));
  $('cloudRemote').value = '';
  $('cloudPreview').value = '';
  cloudScopeSession = null;
  const token = await readCloudScopeSession();
  if (!current()) return;
  const response = await fetch('/api/learning-scope', {credentials: 'same-origin', redirect: 'error', cache: 'no-store'});
  if (!response.ok) throw new Error('Scope request failed');
  const scope = await response.json();
  if (await readCloudScopeSession() !== token) throw new Error('Session changed');
  if (!current()) return;
  cloudScopeSession = token;
  const validId = value => typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
  const localLearner = await getLearner(owner);
  if (!current()) return;
  const households = new Set(scope.subjects.filter(s => (!localLearner?.cloudHouseholdId || s.household_id === localLearner.cloudHouseholdId) && s.id === course && s.learner_id === owner && validId(s.household_id) &&
    scope.learners.some(l => l.id === owner && l.household_id === s.household_id)).map(s => s.household_id));
  for (const id of households) $('cloudHousehold').add(new Option(id, id));
  $('cloudStatus').textContent = households.size ? '請選擇目的家庭。' : '目前科目沒有相符的雲端授權。';
}));

$('cloudHousehold').addEventListener('change', updateCloudControls);
$('cloudConsent').addEventListener('change', updateCloudControls);
$('cloudRestoreConsent').addEventListener('change', updateCloudControls);
$('cloudDiscard').addEventListener('click', resetCloudSync);
$('cloudPreviewButton').addEventListener('click', () => cloudAction(async current => {
  const owner = learnerId;
  const course = subjectId;
  const householdId = $('cloudHousehold').value;
  if (!cloudScopeSession) throw new Error('Session unavailable');
  const client = createCloudSync({householdId, learnerId: owner, subjectId: course}, globalThis.fetch, cloudScopeSession);
  const remote = await client.snapshot();
  if (!current()) return;
  if (remote.status !== 'ok') {
    resetCloudSync();
    $('cloudStatus').textContent = '授權已失效，請重新讀取授權家庭。';
    return;
  }
  const local = await exportSyncScope(owner, course);
  if (!current()) return;
  const operation = await client.prepare(local);
  if (await readCloudScopeSession() !== cloudScopeSession) throw new Error('Session changed');
  if (!current()) return;
  cloudRestorePreview = remote.payload ? {owner, course, householdId, remote, local, session: cloudScopeSession} : null;
  cloudClient = client;
  cloudScopeKey = JSON.stringify([owner, course]);
  cloudReady = true;
  $('cloudRemote').value = JSON.stringify({source: {householdId, learnerId: owner, subjectId: course}, ...remote}, null, 2);
  $('cloudPreview').value = JSON.stringify({destination: {householdId, learnerId: owner, subjectId: course}, operation}, null, 2);
  $('cloudConsent').checked = false;
  $('cloudStatus').textContent = '請核對遠端快照及完整送出內容。';
}));

$('cloudRestore').addEventListener('click', () => cloudAction(async current => {
  const preview = cloudRestorePreview;
  if (!preview || cloudSubmitted || !$('cloudRestoreConsent').checked) return;
  try {
    const {owner, course, householdId, remote, local, session} = preview;
    const client = createCloudSync({householdId, learnerId: owner, subjectId: course}, globalThis.fetch, session);
    const fresh = await client.snapshot();
    if (!current()) return;
    if (fresh.status !== 'ok' || JSON.stringify(fresh) !== JSON.stringify(remote) ||
        await readCloudScopeSession() !== session) throw new Error('Remote snapshot changed');
    if (!current() || owner !== learnerId || course !== subjectId) return;
    await restoreSyncScope(owner, course, fresh.payload, local);
    if (!current()) return;
    resetCloudSync();
    await refreshSubjects(course);
    $('cloudStatus').textContent = '已還原雲端快照至目前科目。';
  } catch {
    if (current()) {
      resetCloudSync();
      $('cloudStatus').textContent = '還原未完成。快照、授權或本機歷史可能已變更，請重新預覽。';
    }
  }
}));

$('cloudSubmit').addEventListener('click', () => cloudAction(async current => {
  if (!cloudReady || !$('cloudConsent').checked || !cloudClient) return;
  cloudSubmitted = true;
  const outcome = await cloudClient.submit();
  if (!current()) return;
  const messages = {
    ok: '同步成功。', access_lost: '授權已失效，請重新讀取授權家庭。',
    conflict: '雲端版本已變更。請檢視差異後重新取得快照。',
    immutable_history: '歷史資料不相容，請檢查雲端資料。',
    operation_mismatch: '操作識別碼不相容，請重新取得快照。',
    resnapshot_required: '同步期限已更新，請重新取得快照。'
  };
  resetCloudSync();
  if (outcome.status === 'conflict') {
    $('cloudRemote').value = JSON.stringify(outcome.remote, null, 2);
    $('cloudPreview').value = JSON.stringify(outcome.proposal, null, 2);
  }
  $('cloudStatus').textContent = messages[outcome.status] || '同步結果未確認。';
}));

let bootstrapBusy = false;
let bootstrapSession = null;
let bootstrapPreview = null;

function updateBootstrapControls() {
  const selected = Boolean($('bootstrapScope').value);
  $('bootstrapLoad').disabled = bootstrapBusy;
  $('bootstrapScope').disabled = bootstrapBusy || !bootstrapSession;
  $('bootstrapName').disabled = bootstrapBusy || !selected;
  $('bootstrapPreview').disabled = bootstrapBusy || !selected || !$('bootstrapName').value.trim();
  $('bootstrapConsent').disabled = bootstrapBusy || !bootstrapPreview;
  $('bootstrapApply').disabled = bootstrapBusy || !bootstrapPreview || !$('bootstrapConsent').checked;
  $('bootstrapDiscard').disabled = bootstrapBusy;
}

function clearBootstrapPreview() {
  bootstrapPreview = null;
  $('bootstrapRemote').value = '';
  $('bootstrapConsent').checked = false;
  $('bootstrapStatus').textContent = '';
  updateBootstrapControls();
}

async function bootstrapAction(action) {
  if (!cloudMode || accountLocked || !boundAccount) return;
  if (bootstrapBusy) return;
  bootstrapBusy = true;
  updateBootstrapControls();
  try {
    if (await checkAccount()) await action();
  } catch {
    if (!await checkAccount()) return;
    clearBootstrapPreview();
    $('bootstrapStatus').textContent = '操作未完成。請重新讀取授權科目，確認快照與本機識別碼。';
  } finally {
    bootstrapBusy = false;
    if (!accountLocked) updateBootstrapControls();
  }
}

$('bootstrapLoad').addEventListener('click', () => bootstrapAction(async () => {
  clearBootstrapPreview();
  bootstrapSession = null;
  $('bootstrapScope').replaceChildren(new Option('請選擇來源科目', ''));
  $('bootstrapName').value = '';
  const token = await readCloudScopeSession();
  const response = await fetch('/api/learning-scope', {credentials: 'same-origin', redirect: 'error', cache: 'no-store'});
  if (!response.ok) throw new Error('Scope request failed');
  const scope = await response.json();
  if (await readCloudScopeSession() !== token) throw new Error('Session changed');
  const validId = value => typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
  for (const subject of scope.subjects) {
    const {household_id: householdId, learner_id: learnerId, id: subjectId} = subject;
    if (![householdId, learnerId, subjectId].every(validId) ||
        !scope.learners.some(l => l.id === learnerId && l.household_id === householdId)) continue;
    const key = {householdId, learnerId, subjectId};
    $('bootstrapScope').add(new Option([householdId, learnerId, subjectId].join(' / '), JSON.stringify(key)));
  }
  bootstrapSession = token;
  $('bootstrapStatus').textContent = '請選擇來源科目並輸入本機名稱。';
}));
$('bootstrapScope').addEventListener('change', () => {
  $('bootstrapName').value = '';
  clearBootstrapPreview();
});
$('bootstrapName').addEventListener('input', clearBootstrapPreview);
$('bootstrapConsent').addEventListener('change', updateBootstrapControls);
$('bootstrapDiscard').addEventListener('click', () => {
  bootstrapSession = null;
  $('bootstrapScope').replaceChildren();
  $('bootstrapName').value = '';
  clearBootstrapPreview();
});
$('bootstrapPreview').addEventListener('click', () => bootstrapAction(async () => {
  clearBootstrapPreview();
  const key = JSON.parse($('bootstrapScope').value);
  const existing = await getLearner(key.learnerId);
  if (existing && existing.cloudHouseholdId !== key.householdId) throw new Error('Local identity conflict');
  const name = existing ? existing.name : normalizeName($('bootstrapName').value, '學習者名稱');
  $('bootstrapName').value = name;
  const session = bootstrapSession;
  const remote = await createCloudSync(key, globalThis.fetch, session).snapshot();
  if (remote.status !== 'ok' || !remote.payload || await readCloudScopeSession() !== session) throw new Error('Snapshot unavailable');
  bootstrapPreview = {key, name, remote, session};
  $('bootstrapRemote').value = JSON.stringify({source: key, localLearnerName: name, ...remote}, null, 2);
  $('bootstrapStatus').textContent = '請核對完整快照並勾選同意。';
}));
$('bootstrapApply').addEventListener('click', () => bootstrapAction(async () => {
  if (!bootstrapPreview || !$('bootstrapConsent').checked) return;
  const {key, name, remote, session} = bootstrapPreview;
  const fresh = await createCloudSync(key, globalThis.fetch, session).snapshot();
  if (fresh.status !== 'ok' || JSON.stringify(fresh) !== JSON.stringify(remote) ||
      await readCloudScopeSession() !== session) throw new Error('Snapshot changed');
  await bootstrapSyncScope(key.householdId, key.learnerId, name, key.subjectId, fresh.payload);
  clearBootstrapPreview();
  await refreshLearners(key.learnerId);
  await refreshSubjects(key.subjectId);
  $('bootstrapStatus').textContent = '已建立本機學習空間。';
}));
updateBootstrapControls();


// Cloud sessions use a separate, immutable storage partition. The legacy local
// workspace is available only through the offline entry point.
const cloudMode = new URL(location.href).searchParams.get('mode') === 'cloud';
const workspace = document.querySelector('main');
let boundAccount = null;
let boundSession = null;
let accountLocked = false;
let identityCheck = null;

function lockAccount(message) {
  accountLocked = true;
  workspace.hidden = true;
  workspace.inert = true;
  workspace.replaceChildren();
  $('accountStatus').textContent = message;
  $('accountLogout').hidden = true;
  $('accountLogin').hidden = false;
}

async function readAccountIdentity() {
  const response = await fetch('/api/account', {credentials: 'same-origin', redirect: 'error', cache: 'no-store'});
  if (!response.ok) throw new Error('Account unavailable');
  const {accountId} = await response.json();
  if (typeof accountId !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(accountId)) throw new Error('Invalid account');
  return accountId.toLowerCase();
}

async function readBoundIdentity() {
  const before = await readCloudScopeSession();
  const account = await readAccountIdentity();
  if (await readCloudScopeSession() !== before) throw new Error('Session changed');
  return {account, session: before};
}

function checkAccount() {
  if (accountLocked || !boundAccount) return Promise.resolve(false);
  if (identityCheck) return identityCheck;
  identityCheck = (async () => {
    try {
      const {account, session} = await readBoundIdentity();
      if (account !== boundAccount || session !== boundSession) throw new Error('Session changed');
      return !accountLocked;
    } catch {
      lockAccount('登入狀態已變更或無法驗證，請重新登入。');
      return false;
    }
  })().finally(() => { identityCheck = null; });
  return identityCheck;
}

async function initializeWorkspace() {
  if (!cloudMode) {
    bindStorageAccount();
    for (const panel of document.querySelectorAll('[data-cloud-only]')) {
      panel.hidden = true;
      panel.inert = true;
    }
    $('accountStatus').textContent = '本機離線工作區';
    $('accountCloud').hidden = false;
    workspace.hidden = false;
    workspace.inert = false;
    await refreshLearners('');
    return;
  }
  try {
    const {account, session} = await readBoundIdentity();
    if (accountLocked) return;
    bindStorageAccount(account);
    boundAccount = account;
    boundSession = session;
    await refreshLearners('');
    if (!await checkAccount()) return;
    $('accountStatus').textContent = '已登入：帳戶專屬工作區';
    $('accountLogout').hidden = false;
    workspace.hidden = false;
    workspace.inert = false;
  } catch {
    lockAccount('無法驗證登入狀態，請重新登入。');
  }
}

if (cloudMode) {
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('learnforge-account-session') : null;
  channel?.addEventListener('message', () => lockAccount('登入狀態已變更，請重新登入。'));
  window.addEventListener('focus', () => { void checkAccount(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) void checkAccount(); });
  window.addEventListener('pageshow', event => { if (event.persisted) lockAccount('請重新登入以開啟工作區。'); });
  setInterval(() => { if (!document.hidden) void checkAccount(); }, 15000);
  $('accountLogin').addEventListener('click', () => channel?.postMessage('session-changing'));
  $('accountLogout').addEventListener('click', async () => {
    const session = boundSession;
    lockAccount('正在登出…');
    channel?.postMessage('session-changing');
    try {
      const response = await fetch('/auth/logout', {method: 'POST', credentials: 'same-origin', redirect: 'error', cache: 'no-store', headers: {'X-CSRF-Token': session}});
      if (response.status !== 204 && response.status !== 401) throw new Error('Logout failed');
      $('accountStatus').textContent = '已登出。';
    } catch {
      $('accountStatus').textContent = '工作區已鎖定，登出未確認，請關閉頁面或重新登入。';
    }
  });
}
void initializeWorkspace().catch(() => lockAccount('工作區無法開啟。'));
