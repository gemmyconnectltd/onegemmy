const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/lib/overview.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const o = {};
vm.runInNewContext(code, { exports: o, URLSearchParams, Date, Math, Number, String });

test('the summary sentence says how the period went and what needs the owner', () => {
  assert.equal(o.summarySentence({ name: 'November', previousName: 'October', salesChange: 'up RWF 120,000', profitChange: 'up RWF 21,000', hasPrevious: true, attention: 5 }),
    'November: sales up RWF 120,000 and profit up RWF 21,000 on October. 5 things need you today.');
  assert.equal(o.summarySentence({ name: 'This week', salesChange: 'down RWF 80,000', profitChange: null, hasPrevious: true, attention: 1 }),
    'This week: sales down RWF 80,000 on the previous period. 1 thing needs you today.');
});

test('with no previous period the comparison is left out', () => {
  assert.equal(o.summarySentence({ name: 'November', previousName: 'October', salesChange: null, profitChange: null, hasPrevious: false, attention: 2 }),
    'November. 2 things need you today.');
  assert.equal(o.summarySentence({ name: 'Today', hasPrevious: false, attention: 0 }), 'Today.');
});

test('large amounts are compact from a billion up, the rest in full', () => {
  assert.equal(o.compactMoney(10_510_000_000, 'RWF'), 'RWF 10.51 B');
  assert.equal(o.compactMoney(20_800_000, 'RWF'), 'RWF 20,800,000');
  assert.equal(o.compactMoney(1234.5, 'USD', 2), 'USD 1,234.50');
  assert.equal(o.compactMoney(-2_000_000_000_000, 'RWF'), 'RWF -2.00 T');
  assert.equal(o.axisAmount(312000), '312k');
  assert.equal(o.axisAmount(4_860_000), '4.9M');
});

test('sections without permission or module are left out, and empty cards are hidden', () => {
  const base = { sales: 4860000, hasMoney: true, topProducts: [1], categories: { rows: [1] }, team: [1], payments: { methods: [1] },
    customers: { bought: 84, walk_ins: 42 }, expenses: { rows: [1] }, attention: 5, latest: 5 };
  assert.deepEqual([...o.visibleSections(base).show],
    ['headline', 'chart', 'attention', 'money', 'topProducts', 'categories', 'team', 'payments', 'customers', 'expenses', 'latest']);
  const seller = { ...base, hasMoney: false, team: null, expenses: null, customers: null };
  assert.deepEqual([...o.visibleSections(seller).show], ['headline', 'chart', 'attention', 'topProducts', 'categories', 'payments', 'latest']);
});

test('an empty period shows one empty state instead of empty cards', () => {
  const r = o.visibleSections({ sales: 0, hasMoney: true, topProducts: [], categories: { rows: [] }, team: [], payments: { methods: [] },
    customers: { bought: 0, walk_ins: 0 }, expenses: { rows: [] }, attention: 1, latest: 5 });
  assert.equal(r.empty, true);
  assert.deepEqual([...r.show], ['headline', 'attention', 'money', 'latest']);
});

test('period from the link, names and comparison month', () => {
  const now = new Date(2026, 11, 1, 9);
  assert.deepEqual({ ...o.periodFromSearch('?period=last_month', now) }, { key: 'last_month', from: '2026-11-01', to: '2026-11-30' });
  assert.deepEqual({ ...o.periodFromSearch('', now) }, { key: 'month', from: '2026-12-01', to: '2026-12-01' });
  assert.deepEqual({ ...o.periodFromSearch('?from=2026-10-05&to=2026-10-09', now) }, { key: 'custom', from: '2026-10-05', to: '2026-10-09' });
  assert.equal(o.periodName({ key: 'last_month', from: '2026-11-01', to: '2026-11-30' }), 'November');
  assert.equal(o.previousName({ from: '2026-11-01', to: '2026-11-30' }), 'October');
  assert.equal(o.previousName({ from: '2026-01-01', to: '2026-01-31' }), 'December');
  assert.equal(o.previousName({ from: '2026-12-01', to: '2026-12-01' }), null);
});

test('payment shares add up to 100, times are exact, busiest window reads naturally', () => {
  assert.deepEqual([...o.shares([520, 310, 120, 50])], [52, 31, 12, 5]);
  assert.deepEqual([...o.shares([1, 1, 1])], [34, 33, 33]);
  assert.equal(o.saleTime('2026-11-30T17:42:00+00:00', 'UTC'), '30 Nov, 17:42');
  assert.equal(o.busiestLabel({ weekday: 6, from_hour: 14, to_hour: 17 }), 'Sat, 2–5 pm');
  assert.equal(o.busiestLabel({ weekday: 1, from_hour: 10, to_hour: 13 }), 'Mon, 10 am–1 pm');
  assert.equal(o.changeIsGood(-5, true), true);
  assert.equal(o.changeIsGood(-5), false);
});
