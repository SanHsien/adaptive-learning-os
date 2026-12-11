import test from 'node:test';
import assert from 'node:assert/strict';
import { validateCatalog, validateAttempt, conceptEvidence } from '../src/core.js';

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
