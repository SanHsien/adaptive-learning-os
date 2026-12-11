import test from 'node:test';
import assert from 'node:assert/strict';
import { validateCatalog, validateAttempt, conceptEvidence, diagnoseConcepts, externalTutorPrompt, dashboardEvidence } from '../src/core.js';

const subjects = [
  {
    name: '合成數學：比例',
    material: '等速移動時，距離等於速度乘時間。速度固定時，時間加倍，距離也加倍。',
    concepts: [{ id: 'ratio', name: '正比例' }],
    questions: [
      { id: 'r1', conceptId: 'ratio', question: '等速時時間加倍，距離如何改變？', kind: 'recall' },
      { id: 'r2', conceptId: 'ratio', question: '每分鐘走 3 公尺，8 分鐘走幾公尺？', kind: 'transfer' }
    ],
    answers: ['加倍', '24 公尺']
  },
  {
    name: '合成自然：熱傳導',
    material: '熱會從較高溫處傳向較低溫處；金屬通常比木材更容易傳熱。',
    concepts: [{ id: 'heat', name: '熱傳導' }],
    questions: [
      { id: 'h1', conceptId: 'heat', question: '熱通常往哪個方向傳遞？', kind: 'recall' },
      { id: 'h2', conceptId: 'heat', question: '同溫熱水中的金屬匙和木匙，哪一支握柄通常先變熱？', kind: 'transfer' }
    ],
    answers: ['高溫傳向低溫', '金屬匙']
  }
];

for (const subject of subjects) {
  test('P3 synthetic evaluation baseline: ' + subject.name, () => {
    const { concepts, questions } = validateCatalog(subject.concepts, subject.questions);
    const concept = concepts[0].id;
    const attempt = (index, result, hints, answer = subject.answers[index]) => {
      const q = questions[index];
      return validateAttempt({ questionId: q.id, question: q.question, kind: q.kind, answer, result, hints });
    };
    const recall = attempt(0, 'correct', 0);
    const hinted = attempt(1, 'correct', 1);
    const transfer = attempt(1, 'correct', 0);
    const error = attempt(1, 'incorrect', 0, '不知道');
    assert.deepEqual(conceptEvidence(concept, questions, []),
      { total: 2, attempted: 0, independent: 0, transfer: 0, needsPractice: 0 });
    assert.deepEqual(conceptEvidence(concept, questions, [recall, hinted]),
      { total: 2, attempted: 2, independent: 1, transfer: 0, needsPractice: 1 });
    assert.deepEqual(conceptEvidence(concept, questions, [recall, hinted, transfer]),
      { total: 2, attempted: 2, independent: 2, transfer: 1, needsPractice: 0 });
    assert.deepEqual(conceptEvidence(concept, questions, [recall, transfer, error]),
      { total: 2, attempted: 2, independent: 1, transfer: 0, needsPractice: 1 });
    const otherSubject = subjects.find(item => item !== subject);
    assert.equal(conceptEvidence(otherSubject.concepts[0].id, otherSubject.questions, [recall, transfer]).attempted, 0);
  });
}

for (const subject of subjects) {
  test('P3 adaptive diagnosis and next question: ' + subject.name, () => {
    const { concepts, questions } = subject;
    const attempt = (index, result, hints) => {
      const q = questions[index];
      return { questionId: q.id, question: q.question, kind: q.kind,
        answer: subject.answers[index], result, hints };
    };
    const diagnose = attempts => diagnoseConcepts(concepts, questions, attempts)[0];
    const recall = attempt(0, 'correct', 0);
    const hinted = attempt(1, 'correct', 1);
    const transfer = attempt(1, 'correct', 0);
    const error = attempt(1, 'incorrect', 0);
    assert.equal(diagnose([]).state, 'unknown');
    assert.equal(diagnose([]).nextQuestion.id, questions[0].id);
    assert.equal(diagnose([recall]).state, 'recall');
    assert.equal(diagnose([recall]).nextQuestion.id, questions[1].id);
    assert.equal(diagnose([recall, hinted]).state, 'hinted');
    assert.equal(diagnose([recall, error]).state, 'incorrect');
    assert.equal(diagnose([recall, transfer]).state, 'transfer');
    assert.equal(diagnose([recall, transfer]).nextQuestion, null);
    assert.equal(diagnose([recall, transfer, error]).state, 'regression');
    assert.equal(diagnose([recall, transfer, error]).nextQuestion.id, questions[1].id);
    assert.equal(diagnose([recall, transfer, error, transfer]).state, 'transfer');
    assert.equal(diagnose([{...recall, question: 'unrelated'}]).state, 'unknown');
    assert.equal(diagnose([{...recall, kind: 'transfer'}]).state, 'unknown');
    const other = subjects.find(item => item !== subject);
    assert.equal(diagnoseConcepts(other.concepts, other.questions, [recall, transfer])[0].state, 'unknown');
  });
}

test('external tutor preview requires scoped ownership and explicit data selection', () => {
  const learner = {id: 'synthetic-a', name: 'Synthetic Learner A'};
  const subject = {id: 'course-a', learnerId: learner.id, name: 'Math', material: 'Synthetic material marker'};
  const attempts = [{question: 'Synthetic question marker', answer: 'Private answer marker', result: 'correct', hints: 0}];
  const minimal = externalTutorPrompt(learner, subject, attempts);
  assert.doesNotMatch(minimal, /Synthetic Learner A|Synthetic material marker|Synthetic question marker|Private answer marker/);
  const material = externalTutorPrompt(learner, subject, attempts, {includeMaterial: true});
  assert.match(material, /Synthetic material marker/);
  assert.doesNotMatch(material, /Synthetic question marker/);
  const summary = externalTutorPrompt(learner, subject, attempts, {includeAttempts: true});
  assert.match(summary, /Synthetic question marker/);
  assert.doesNotMatch(summary, /Synthetic material marker|Private answer marker|Synthetic Learner A/);
  assert.throws(() => externalTutorPrompt({id: 'synthetic-b'}, subject, attempts, {includeMaterial: true, includeAttempts: true}));
});

test('tutor diagnosis is opt-in and summarizes only matching attempted concepts', () => {
  const learner = {id: 'synthetic-a'};
  const subject = {...subjects[0], learnerId: learner.id,
    concepts: [...subjects[0].concepts, {id: 'other', name: 'Hidden concept marker'}],
    questions: [...subjects[0].questions, {id: 'hidden', conceptId: 'other', question: 'Hidden catalog marker', kind: 'recall'}]};
  const q = subject.questions[0];
  const attempt = {questionId: q.id, question: q.question, kind: q.kind, result: 'correct', hints: 0, answer: 'Private answer marker'};
  const hinted = {...attempt, hints: 1};
  const render = (attempts, includeAttempts = true) => externalTutorPrompt(learner, subject, attempts, {includeAttempts});
  assert.doesNotMatch(render([hinted], false), /本機診斷摘要|提示後答對 1/);
  assert.match(render([hinted]), /退步 0；錯誤 0；提示後答對 1；獨立遷移 0；獨立回憶 0/);
  const regression = render([attempt, hinted]);
  assert.match(regression, /退步 1；錯誤 0；提示後答對 0/);
  assert.match(regression, /提示後答對不得視為獨立精熟/);
  assert.doesNotMatch(regression, /Hidden concept marker|Hidden catalog marker|Private answer marker/);
  assert.match(render([{...attempt, question: 'obsolete'}]), /尚無符合目前題庫的診斷證據/);
});

test('dashboard counts only latest matching catalog attempts', () => {
  const questions = subjects[0].questions;
  const attempt = (q, result, hints) => ({questionId: q.id, question: q.question, kind: q.kind, result, hints});
  const recall = attempt(questions[0], 'correct', 0);
  const transfer = attempt(questions[1], 'correct', 0);
  assert.deepEqual(dashboardEvidence(questions, []), {recall: 0, transfer: 0, hinted: 0, incorrect: 0, unseen: 2});
  assert.deepEqual(dashboardEvidence(questions, [recall, transfer]), {recall: 1, transfer: 1, hinted: 0, incorrect: 0, unseen: 0});
  assert.deepEqual(dashboardEvidence(questions, [recall, transfer,
    {...recall, result: 'incorrect'}, {...transfer, hints: 1},
    {...recall, question: 'unrelated'}, {...transfer, kind: 'recall'},
    attempt(subjects[1].questions[0], 'correct', 0)]),
    {recall: 0, transfer: 0, hinted: 1, incorrect: 1, unseen: 0});
  assert.deepEqual(dashboardEvidence(subjects[1].questions, [recall, transfer]),
    {recall: 0, transfer: 0, hinted: 0, incorrect: 0, unseen: 2});
});
