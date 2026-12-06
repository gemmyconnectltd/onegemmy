const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/lib/cashPlan.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const lib = {};
vm.runInNewContext(code, { exports: lib });

// The same situations the backend tests check (backend/tests/test_cash_control.py): the screen must ask for a reason exactly when the server will.
test('QA-FE-001 a partial deposit of unexplained cash leaves the rest to explain (8,000 collected, 5,000 banked)', () => {
  const p = lib.planDeposit([{ key: 'b', amount: 8000, available: 8000, unexplained: 8000 }], 5000);
  assert.equal(p.unexplained, 3000);
  assert.equal(p.remaining, 3000);
});

test('QA-FE-002 cash already explained by an open case is banked first; new cash keeps needing a reason', () => {
  // 2,000 explained by a case + 5,000 of new cash in the same batch; depositing 2,000 banks the explained cash first.
  const p = lib.planDeposit([{ key: 'b', amount: 7000, available: 7000, unexplained: 5000 }], 2000);
  assert.equal(p.unexplained, 5000);
  const more = lib.planDeposit([{ key: 'b', amount: 7000, available: 7000, unexplained: 5000 }], 4000);
  assert.equal(more.unexplained, 3000);
  assert.equal(more.remaining, 3000);
});

test('QA-FE-003 a full deposit leaves nothing to explain, across batches oldest first', () => {
  const lines = [{ key: 'old', amount: 1000, available: 1000, unexplained: 1000 }, { key: 'new', amount: 2500, available: 2500, unexplained: 2500 }];
  assert.deepEqual([lib.planDeposit(lines, 3500).unexplained, lib.planDeposit(lines, 3500).remaining], [0, 0]);
  const part = lib.planDeposit(lines, 1500);
  assert.deepEqual(Array.from(part.rows, (r) => r.take), [1000, 500]);
  assert.equal(part.unexplained, 2000);
});

test('QA-FE-004 exported CSV escapes commas, quotes and line breaks and keeps every row', () => {
  const csv = lib.toCsv([{ a: 'Kigali, HQ', b: 'He said "ok"', c: 'two\nlines' }, { a: null, b: 0, c: 1500.5 }],
    [{ label: 'Branch', value: (r) => r.a }, { label: 'Note', value: (r) => r.b }, { label: 'Amount', value: (r) => r.c }]);
  assert.equal(csv, 'Branch,Note,Amount\n"Kigali, HQ","He said ""ok""","two\nlines"\n,0,1500.5');
});
