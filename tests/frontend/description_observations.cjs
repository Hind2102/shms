/* Run with node tests/frontend/description_observations.cjs. */
const assert = require('node:assert/strict');
const { ObservationReview } = require(
  process.env.SHMS_UI_MODULE || '../../shms/static/observation-review.js',
);

const text = 'Liquid beneath a pump and a hose across the route.';
const liquid = {
  title: 'Liquid beneath pump',
  group: 'condition',
  category: 'liquid',
  subtype: null,
  quote: 'Liquid beneath a pump',
  tags: [],
};
const hose = {
  title: 'Hose across the route',
  group: 'condition',
  category: 'access',
  subtype: null,
  quote: 'a hose across the route',
  tags: [],
};
const manual = { title: 'Glove not worn', group: 'act', category: 'ppe', subtype: 'gloves', tags: [] };
const review = new ObservationReview();
const preserved = review.addManual(manual);
review.confirm(preserved, text);
const [a, b] = review.addRun({ run_id: 49, description: text, observations: [liquid, hose] });
assert.deepEqual(review.active(), [preserved, a, b]);
assert.throws(() => review.decisions(text), /confirm|review/i);
review.confirm(a, text);
review.confirm(b, text);
assert.deepEqual(
  review.decisions(text).map((d) => d.decision),
  ['confirmed', 'confirmed'],
);
const changed = 'The liquid was cleaned; a hose is now on the route.';
assert.throws(() => review.decisions(changed), /review/i);
assert.equal(review.isReviewed(preserved, changed), true);
review.dismiss(a, changed);
review.change(b, { ...hose, title: 'Hose blocking aisle', tags: ['walking'] });
review.confirm(b, changed);
assert.deepEqual(
  review.decisions(changed).map((d) => [d.decision, d.reviewed_current_text]),
  [
    ['dismissed', true],
    ['edited', true],
  ],
);
review.restore(a);
const split = review.split(b);
assert.notEqual(split.id, b.id);
assert.equal(review.isReviewed(split, changed), false);
review.change(split, { ...manual, title: 'Other observed activity' });
review.confirm(split, changed);
review.confirm(b, changed);
review.confirm(a, changed);
assert.equal(review.decisions(changed)[1].decision, 'split');
review.combine(a, b);
review.confirm(a, changed);
assert.equal(review.active().length, 3);
assert.ok(a.tags.includes('access'));
assert.equal(review.decisions(changed)[0].decision, 'combined');
assert.equal(review.decisions(changed)[1].decision, 'split');
assert.equal(review.addRun({ run_id: 49, description: text, observations: [liquid, hose] }).length, 0);
console.log('Observation review preserves human choices, stale decisions, splits, merges and sources.');
