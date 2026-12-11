import { nextReviewDue, REVIEW_INTERVALS } from '../src/core.js';

const DAY = 86400000;
const start = new Date('2026-01-01T12:00:00Z');
const horizon = 90;
const policies = [
  ['current', REVIEW_INTERVALS],
  ['shorter', [1, 2, 4, 8]],
  ['longer', [2, 5, 10, 21]],
  ['fixed', [3, 3, 3, 3]]
];

function random(seed) {
  return () => {
    seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
    return seed / 4294967296;
  };
}

function simulate(name, intervals, initialHalfLife, growth) {
  let reviews = 0;
  let successes = 0;
  let retention = 0;
  const items = 1000;
  for (let i = 0; i < items; i++) {
    const draw = random(i + 20261212);
    let halfLife = initialHalfLife;
    let last = 0;
    let due = intervals[0];
    let streak = 0;
    const attempts = [];
    for (let day = 1; day <= horizon; day++) {
      const probability = 2 ** (-(day - last) / halfLife);
      retention += probability;
      if (day !== due) continue;
      const correct = draw() < probability;
      reviews++;
      successes += Number(correct);
      const attempt = { questionId: 'synthetic', result: correct ? 'correct' : 'incorrect', hints: 0 };
      const now = new Date(start.getTime() + day * DAY);
      if (name === 'current') {
        due = Math.round((Date.parse(nextReviewDue(attempts, attempt, now)) - start.getTime()) / DAY);
      } else {
        due = day + intervals[correct ? Math.min(streak, intervals.length - 1) : 0];
      }
      attempts.push(attempt);
      streak = correct ? streak + 1 : 0;
      halfLife = correct ? halfLife * growth : Math.max(initialHalfLife, halfLife * 0.6);
      last = day;
    }
  }
  return { reviewsPerItem: +(reviews / items).toFixed(2), recall: +(successes / reviews).toFixed(3), meanDailyRetention: +(retention / (items * horizon)).toFixed(3) };
}

for (const [label, initialHalfLife, growth] of [['slow', 2, 1.4], ['medium', 4, 1.8], ['fast', 7, 2.2]]) {
  for (const [name, intervals] of policies) {
    console.log(JSON.stringify({ scenario: label, policy: name, ...simulate(name, intervals, initialHalfLife, growth) }));
  }
}
