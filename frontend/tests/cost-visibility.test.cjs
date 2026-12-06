const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/lib/costVisibility.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const api = {};
vm.runInNewContext(code, { exports: api, require: name => name === '@/lib/auth' ? { useAuth: () => ({}) } : require(name) });

test('cost prices show for owners, administrators and people granted "See cost prices", as on the server', () => {
  assert.equal(api.canSeeCost({ isSuperuser: true, role: 'owner', permissions: [] }), true);
  assert.equal(api.canSeeCost({ role: 'Admin', permissions: [] }), true);
  assert.equal(api.canSeeCost({ role: 'Store Manager', permissions: ['items:read', 'cost_prices:read'] }), true);
  assert.equal(api.canSeeCost({ role: 'Cashier', permissions: ['items:read', 'pos:create'] }), false);
  assert.equal(api.canSeeCost({ role: 'member', permissions: [] }), false);  // no legacy "members see everything" fallback for costs
  assert.equal(api.canSeeCost(null), false);
});

test('a hidden stock value shows as a dash, never as zero', () => {
  const money = n => `RWF ${n}`;
  assert.equal(api.atCost(null, money), '—');
  assert.equal(api.atCost(undefined, money), '—');
  assert.equal(api.atCost(0, money), 'RWF 0');
  assert.equal(api.atCost(1500, money), 'RWF 1500');
});

test('entering a purchase price is its own grant: seeing costs is not enough', () => {
  assert.equal(api.canChangeCost({ role: 'Branch Manager', permissions: ['cost_prices:read'] }), false);
  assert.equal(api.canChangeCost({ role: 'Operations Manager', permissions: ['cost_prices:read', 'cost_prices:update'] }), true);
  assert.equal(api.canChangeCost({ isSuperuser: true, role: 'owner' }), true);
  assert.equal(api.canChangeCost({ role: 'admin' }), true);
  assert.equal(api.canChangeCost({ role: 'Cashier', permissions: [] }), false);
});
