const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/lib/code128.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const c = {};
vm.runInNewContext(code, { exports: c });

// reportlab's Code128 (what the PDF prints), written as letters: upper case a bar, lower case a space, A=1 … D=4 modules wide.
const fromReportlab = (s) => [...s].map((ch) => ch.toUpperCase().charCodeAt(0) - 64);

test('the screen barcode is the same symbol as the PDF one', () => {
  assert.deepEqual([...c.code128Values('ABC')], [104, 33, 34, 35, 1, 106]);
  assert.deepEqual([...c.code128Widths('ABC')], fromReportlab('BaAbAdAaAcBcAcAaBcAcAcBaBbBaBbBcCaAaB'));
  assert.deepEqual([...c.code128Values('ORD-XY')], [104, 47, 50, 36, 13, 56, 57, 3, 106]);
  assert.deepEqual([...c.code128Widths('ORD-XY')], fromReportlab('BaAbAdAcCaBaBcAaCaAaBcAcAbBaCbCcAaBaCaBaAcAbAbBcBcCaAaB'));
});

test('characters Code 128 B cannot carry are refused, not printed wrong', () => {
  assert.throws(() => c.code128Values('é'));
});
