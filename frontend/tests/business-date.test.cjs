const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/lib/date.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const load = () => { const v = {}; vm.runInNewContext(code, { exports: v, Intl, Date, Number, String, Math }); return v; };

test('a sale shows the same business date and time whatever the device is set to', () => {
  const v = load();
  v.setBusinessTimeZone('Africa/Kigali');
  assert.equal(v.fmtDateTime('2026-12-10T08:30:00Z'), '10 Dec 2026, 10:30');  // 10:30 in Kigali, stored as 08:30 UTC
});

test('near midnight the business day is Kigali\'s, not UTC\'s or the device\'s', () => {
  const v = load();
  v.setBusinessTimeZone('Africa/Kigali');
  assert.equal(v.businessDay('2026-12-10T21:50:00Z'), '2026-12-10');  // 23:50 Kigali
  assert.equal(v.fmtDateTime('2026-12-10T21:50:00Z'), '10 Dec 2026, 23:50');
  assert.equal(v.businessDay('2026-12-10T22:10:00Z'), '2026-12-11');  // 00:10 Kigali the next day, still 10 Dec in UTC
  assert.equal(v.fmtDateTime('2026-12-10T22:10:00Z'), '11 Dec 2026, 00:10');
});

test('a plain date is a calendar day and is never shifted', () => {
  const v = load();
  v.setBusinessTimeZone('America/Los_Angeles');
  assert.equal(v.fmtDate('2026-12-10'), '10 Dec 2026');
});

test('date-and-time inputs read and write the business clock', () => {
  const v = load();
  v.setBusinessTimeZone('Africa/Kigali');
  assert.equal(v.toBusinessInput('2026-12-10T08:30:00Z'), '2026-12-10T10:30');
  assert.equal(v.fromBusinessInput('2026-12-10T10:30'), '2026-12-10T08:30:00.000Z');
  assert.equal(v.fromBusinessInput('2026-12-11T00:10'), '2026-12-10T22:10:00.000Z');
  assert.equal(v.fromBusinessInput('2026-03-29T02:30', 'Europe/London'), '2026-03-29T01:30:00.000Z');  // round trip across a clock change
});

test('an unknown time zone name is ignored', () => {
  const v = load();
  v.setBusinessTimeZone('Not/AZone');
  assert.equal(v.businessTimeZone(), undefined);
});
