const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/lib/packaging.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const v = {};
vm.runInNewContext(code, { exports: v });
const box = { size: 60, pack: 'Box', base: 'pcs' };

test('stock shows its equivalent in whole packages and the pieces left over', () => {
  assert.equal(v.formatPackStock(1200, box), '1,200 pcs (20 Box)');
  assert.equal(v.formatPackStock(1199, box), '1,199 pcs (19 Box + 59 pcs)');
  assert.equal(v.formatPackStock(60, box), '60 pcs (1 Box)');
  assert.equal(v.formatPackStock(59, box), '59 pcs');
  assert.equal(v.formatPackStock(0, box), '0 pcs');
  assert.equal(v.formatPackStock(-3, box), '-3 pcs');
});

test('a product without a package shows its plain quantity, as before', () => {
  const plain = v.packagingOf({ conversion_factor: 1, unit: { name: 'Piece', abbreviation: 'pcs' }, purchase_unit: { name: 'Box' } });
  assert.equal(plain.pack, null);
  assert.equal(v.formatPackStock(1199, plain), '1,199');
});

test('decimal pack sizes divide without float drift', () => {
  const sack = { size: 2.5, pack: 'Sack', base: 'kg' };
  assert.equal(v.formatPackStock(10, sack), '10 kg (4 Sack)');
  assert.equal(v.formatPackStock(7.6, sack), '7.6 kg (3 Sack + 0.1 kg)');
  assert.deepEqual(JSON.parse(JSON.stringify(v.packBreakdown(0.3, 0.1))), null);
});
