import test from 'node:test';
import assert from 'node:assert/strict';
import { conceptEvidence, reviewQueue, nextReviewDue } from '../src/core.js';

test('latest evidence per question distinguishes duplicate text and regression', () => {
  const questions = [
    {id:'a', conceptId:'c', question:'same', kind:'recall'},
    {id:'b', conceptId:'c', question:'same', kind:'transfer'},
    {id:'d', conceptId:'c', question:'new', kind:'recall'},
    {id:'e', conceptId:'other', question:'other', kind:'recall'}
  ];
  const attempts = [
    {questionId:'a', question:'same', kind:'recall', result:'correct', hints:0},
    {questionId:'b', question:'same', kind:'transfer', result:'correct', hints:0},
    {questionId:'a', question:'same', kind:'recall', result:'incorrect', hints:0},
    {question:'same', kind:'recall', result:'correct', hints:0}
  ];
  assert.deepEqual(conceptEvidence('c', questions, attempts), {
    total:3, attempted:2, independent:1, transfer:1, needsPractice:1
  });
  assert.equal(reviewQueue(attempts).mistakes.length,1);
  const now = new Date('2026-01-10T12:00:00Z');
  assert.equal(nextReviewDue(attempts, {...attempts[0]}, now), new Date('2026-01-11T12:00:00Z').toISOString());
  assert.equal(nextReviewDue(attempts, {...attempts[1]}, now), new Date('2026-01-13T12:00:00Z').toISOString());
});
