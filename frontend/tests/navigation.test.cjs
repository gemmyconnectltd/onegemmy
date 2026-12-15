const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const compile = file => ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/lib', file), 'utf8'), { compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020} }).outputText;
/** navigation.ts with NEXT_PUBLIC_FEATURE_TILL_MANAGEMENT set (or not), the way Next inlines it at build time. */
function loadNav(env = {}) {
  const process = { env };
  const features = {};
  vm.runInNewContext(compile('features.ts'), { exports: features, process });
  const out = {};
  vm.runInNewContext(compile('navigation.ts'), {exports: out, process, require: name => {if (name === './features') return features; if(name !== 'lucide-react')throw Error(name);return new Proxy({}, {get: (_, key) => key});}});
  return out;
}
const nav = loadNav();
const plain = value => JSON.parse(JSON.stringify(value));

test('keeps every existing module and groups them by what people do', () => {
  const expected = [
    ['Overview'], ['Point of Sale','Sales','Discounts & Promotions','Inventory','Purchases','Services'],
    ['Overview','Production','Recipes','Materials','Resources','Quality','Production Costing','Reports','Manufacturing Settings'],
    ['Customers','CRM'],
    ['Expenses','Debt Management','Undeposited Funds','Accounting'], ['HR'], ['Business Reports','Accounting Reports'],
    ['Team & Access','Approval Management','Branch Management','Subscription & Billing','Business Settings','Help & Support'],
  ];
  assert.deepEqual(plain(nav.PRIMARY_NAV_GROUPS.map(group => group.items.map(item => item.name))), expected);
  assert.deepEqual(plain(nav.PRIMARY_NAV_GROUPS.map(group => group.label)), ['Workspace','Operations','Manufacturing','Relationships','Finance','People','Insights & Analytics','Administration']);
  const hrefs = nav.PRIMARY_NAV_GROUPS.flatMap(group => group.items.map(item => item.href));
  assert.equal(hrefs.length, new Set(hrefs).size);
  assert.equal(new Set(nav.PRIMARY_NAV_GROUPS.map(group => group.id)).size, nav.PRIMARY_NAV_GROUPS.length);
});
const enabledFeatures = Object.fromEntries(nav.PRIMARY_NAV_GROUPS.flatMap(g => g.items).filter(i => i.feature).map(i => [i.feature,true]));
test('reuses feature, module and permission gates and never returns an empty group', () => {
  const names = groups => groups.flatMap(group => group.items.map(item => item.name));
  assert.equal(names(nav.visiblePrimaryNavigation(enabledFeatures, () => true, () => true)).length, 28);  // manufacturing: 7 area rows visible (Production Costing appears when switched on)
  assert.equal(names(nav.visiblePrimaryNavigation(enabledFeatures, () => true, () => true)).includes('Subscription & Billing'), false);
  const denied = nav.visiblePrimaryNavigation(undefined, () => false, () => false);
  assert.deepEqual(plain(names(denied)), ['Overview','Help & Support']);
  assert.ok(denied.every(group => group.items.length > 0));
  const disabled = names(nav.visiblePrimaryNavigation({...enabledFeatures,services:false}, () => true, () => true));
  assert.equal(disabled.includes('Services'), false);
  assert.equal(disabled.includes('Production'), true);
  const salesDisabled = names(nav.visiblePrimaryNavigation({...enabledFeatures,sales:false,pos:false,discounts:false}, () => true, () => true));
  assert.equal(salesDisabled.includes('Sales'), false);
  assert.equal(salesDisabled.includes('Point of Sale'), false);
  // POS and Discounts are modules of their own: switching one off leaves Sales and the other in place.
  const posOff = names(nav.visiblePrimaryNavigation({...enabledFeatures,pos:false}, () => true, () => true));
  assert.deepEqual([posOff.includes('Sales'), posOff.includes('Point of Sale'), posOff.includes('Discounts & Promotions')], [true, false, true]);
  const discountsOff = names(nav.visiblePrimaryNavigation({...enabledFeatures,discounts:false}, () => true, () => true));
  assert.deepEqual([discountsOff.includes('Sales'), discountsOff.includes('Point of Sale'), discountsOff.includes('Discounts & Promotions')], [true, true, false]);
  // Accounting Reports sits under Insights & Analytics for anyone with access to Accounting and journal_entries:read.
  const finance = names(nav.visiblePrimaryNavigation(enabledFeatures, module => module === 'accounting', p => p === 'journal_entries:read'));
  assert.ok(finance.includes('Accounting Reports'));
  assert.ok(!names(nav.visiblePrimaryNavigation(enabledFeatures, module => module === 'accounting', () => false)).includes('Accounting Reports'));
  assert.ok(names(nav.visiblePrimaryNavigation(enabledFeatures, module => module === 'reports', p => p === 'reports:read')).includes('Business Reports'));
  assert.ok(!names(nav.visiblePrimaryNavigation(enabledFeatures, () => true, () => false)).includes('Business Reports'));
  assert.ok(!names(nav.visiblePrimaryNavigation({...enabledFeatures, reports:false}, () => true, () => true)).includes('Business Reports'));
  assert.equal(nav.isPrimaryActive('/accounting/reports', nav.PRIMARY_NAV_GROUPS.flatMap(g => g.items).find(i => i.name === 'Accounting')), false);
  const onlyUsers = names(nav.visiblePrimaryNavigation(undefined, () => false, p => p === 'users:read'));
  assert.deepEqual(plain(onlyUsers), ['Overview','Team & Access','Help & Support']);
});
test('a cashier-like user sees no finance, people or administration clutter', () => {
  const cashier = new Set(['sales','pos']);
  const groups = nav.visiblePrimaryNavigation({sales:true,pos:true}, module => cashier.has(module), () => false);
  const names = groups.flatMap(group => group.items.map(item => item.name));
  assert.deepEqual(plain(names), ['Overview','Point of Sale','Sales','Help & Support']);
  assert.equal(groups.some(group => group.label === 'Finance' || group.label === 'People'), false);
});
test('Administration items activate on their own page only, not their siblings', () => {
  const admin = nav.PRIMARY_NAV_GROUPS.find(group => group.id === 'administration').items;
  const byName = Object.fromEntries(admin.map(item => [item.name, item]));
  assert.equal(nav.isPrimaryActive('/settings/users', byName['Team & Access']), true);
  assert.equal(nav.isPrimaryActive('/settings/users', byName['Business Settings']), false);
  assert.equal(nav.isPrimaryActive('/settings', byName['Business Settings']), true);
  assert.equal(nav.isPrimaryActive('/settings/security', byName['Business Settings']), true);
  assert.equal(nav.isPrimaryActive('/settings/billing', byName['Subscription & Billing']), true);
  assert.equal(nav.isPrimaryActive('/branches/abc', byName['Branch Management']), true);
  assert.equal(nav.isPrimaryActive('/dashboard', nav.PRIMARY_NAV_GROUPS[0].items[0]), true);
  assert.equal(nav.isPrimaryActive('/sales/orders', nav.PRIMARY_NAV_GROUPS[1].items.find(item => item.name === 'Sales')), true);
  const pointOfSale = nav.PRIMARY_NAV_GROUPS[1].items.find(item => item.href === '/pos');
  assert.equal(nav.isPrimaryActive('/pos', pointOfSale), true);
  assert.equal(nav.isPrimaryActive('/pos/checkout', pointOfSale), true);
  assert.equal(nav.isPrimaryActive('/sales-reports', nav.PRIMARY_NAV_GROUPS[1].items[0]), false);
});
test('second sidebar has a title for every module and groups long lists', () => {
  const settings = can => nav.visibleModuleLinks('settings', can);
  assert.deepEqual(plain(settings(() => true)), []);  // Settings has no second sidebar: its pages live in the main sidebar
  for (const key of Object.keys(nav.MODULE_NAV)) assert.ok(nav.MODULE_TITLES[key] && nav.MODULE_TITLES[key].title && nav.MODULE_TITLES[key].blurb, key);
  assert.deepEqual(plain(nav.MODULE_NAV.inventory.map(link => link.href)), [
    '/inventory',
    '/inventory/products',
    '/inventory/branch-prices',
    '/inventory/stock',
    '/inventory/movements',
    '/inventory/transfers',
    '/inventory/counts',
    '/inventory/warehouses',
    '/inventory/stock-by-warehouse',
    '/inventory/products/settings',
  ]);
  assert.ok(nav.MODULE_NAV.inventory[0].exact);
  // Products stays active on a product's page; its settings have their own tab.
  const tab = href => nav.MODULE_NAV.inventory.find(link => link.href === href);
  assert.equal(nav.isModuleLinkActive('/inventory/products/abc', tab('/inventory/products')), true);
  assert.equal(nav.isModuleLinkActive('/inventory/products/settings', tab('/inventory/products')), false);
  assert.equal(nav.isModuleLinkActive('/inventory/products/settings', tab('/inventory/products/settings')), true);
  assert.equal(nav.isModuleLinkActive('/inventory/categories', tab('/inventory/products/settings')), true);
  // Branch prices is a per-business switch: shown only when the business has it.
  const inventoryTabs = features => plain(nav.visibleModuleLinks('inventory', () => true, features).map(link => link.href));
  assert.ok(!inventoryTabs({ inventory: true }).includes('/inventory/branch-prices'));
  assert.ok(inventoryTabs({ inventory: true, branch_pricing: true }).includes('/inventory/branch-prices'));
  assert.deepEqual(plain(nav.MODULE_NAV.inventory.filter(link => link.group).map(link => link.group)), []);
});
test('both sidebar surfaces use the same expense, debt and accounting module links', () => {
  assert.deepEqual(plain(nav.MODULE_NAV.expenses.map(item => item.href)), ['/expenses/list','/expenses/categories']);
  assert.deepEqual(plain(nav.MODULE_NAV.debts.map(item => item.href)), plain(nav.DEBT_NAV.map(item => item.href)));
  assert.deepEqual(plain(nav.MODULE_NAV.accounting.map(item => item.href)), plain(nav.ACCOUNTING_NAV.map(item => item.href)));
});
test('deep links activate the correct submenu without highlighting a sibling', () => {
  const primary = nav.PRIMARY_NAV_GROUPS.flatMap(group => group.items);
  const discounts = primary.find(item => item.name === 'Discounts & Promotions');
  const sales = primary.find(item => item.name === 'Sales');
  assert.equal(nav.isPrimaryActive('/sales/discounts/new', discounts), true);
  assert.equal(nav.isPrimaryActive('/sales/discounts/new', sales), false);
  assert.equal(nav.MODULE_NAV.sales.some(item => item.href === discounts.href), false);
  assert.equal(nav.isModuleLinkActive('/sales/orders', nav.MODULE_NAV.sales[0]), true);
  assert.equal(nav.isModuleLinkActive('/sales/returns', nav.MODULE_NAV.sales[0]), false);
  assert.equal(nav.isModuleLinkActive('/expenses/new', nav.MODULE_NAV.expenses[0]), true);
  assert.equal(nav.isModuleLinkActive('/sales/orders-unrelated', nav.MODULE_NAV.sales[0]), false);
});
test('Purchases, Inventory and Cash Management have operational overviews; other modules keep reports separate', () => {
  for (const [module, links] of Object.entries(nav.MODULE_NAV)) {
    if (module === 'reports' || module === 'procurement' || module === 'inventory' || module === 'cash') continue;
    assert.equal(links.some(link => /overview/i.test(String(link.nameKey)) || /overview/i.test(String(link.label ?? ''))), false, module);
  }
  assert.ok(nav.MODULE_NAV.procurement.some(link => link.href === '/procurement' && link.exact));
  assert.ok(nav.MODULE_NAV.inventory.some(link => link.href === '/inventory' && link.exact));
  assert.ok(nav.MODULE_NAV.cash.some(link => link.href === '/cash-management' && link.exact));
  for (const route of ['/procurement/orders', '/procurement/receipts', '/procurement/bills', '/procurement/returns']) assert.ok(nav.MODULE_NAV.procurement.some(link => link.href === route));
  assert.deepEqual(plain(nav.MODULE_NAV.reports.map(link => link.href)), ['/reports','/reports/daily','/reports/salespeople','/reports/sales','/reports/finance','/reports/undeposited','/reports/stock','/reports/purchases','/reports/customers']);
  assert.equal(nav.isModuleLinkActive('/reports/branches/51fcb5bf-bbf1-4622-bb35-5759ae4c760f', nav.MODULE_NAV.reports[0]), true);
  assert.ok(nav.MODULE_NAV.sales.some(link => link.href === '/sales/deals'));
});

test('no page is listed twice: not across modules and not in both sidebars', () => {
  const second = Object.entries(nav.MODULE_NAV).flatMap(([module, links]) => links.map(link => ({module, href: link.href})));
  const hrefs = second.map(link => link.href);
  // One deliberate exception: the salesperson report is a Reports tab for owners and Sales → Team performance for staff, who cannot open Business reports.
  assert.deepEqual(plain(hrefs.filter((href, index) => hrefs.indexOf(href) !== index && href !== '/reports/salespeople')), []);
  const primary = new Set(nav.PRIMARY_NAV_GROUPS.flatMap(group => group.items.map(item => item.href)));
  // The only overlap allowed is a module's own Overview, which is the page its main-sidebar link opens, and the first page
  // of each area of a module run as separate areas (Manufacturing), which its main-sidebar row opens.
  const overlap = second.filter(link => primary.has(link.href) && !nav.AREA_MODULES.has(link.module) && !nav.MODULE_NAV[link.module].some(other => other.exact && other.href === link.href));
  assert.deepEqual(plain(overlap), []);
});
test('suppliers are managed under Purchases only', () => {
  assert.equal(Object.values(nav.MODULE_NAV).flat().filter(link => /suppliers$/.test(link.href)).length, 1);
  assert.ok(nav.MODULE_NAV.procurement.some(link => link.href === '/procurement/suppliers'));
});
test('every module a menu item depends on is a real feature in the platform catalogue', () => {
  // Mirrors the feature_flags catalogue; a key missing from it would make the module unreachable for every business.
  const catalogue = new Set(['accounting', 'appointments', 'crm', 'hr', 'inventory', 'manufacturing', 'procurement', 'queue', 'repairs', 'reports', 'sales', 'services', 'discounts', 'pos']);
  const used = nav.PRIMARY_NAV_GROUPS.flatMap(group => group.items).map(item => item.feature).filter(Boolean);
  assert.ok(used.length > 0);
  for (const key of used) assert.ok(catalogue.has(key), key);
  assert.equal(names(nav.visiblePrimaryNavigation({ sales: false }, () => true, () => true)).includes('Customers'), false);

  function names(groups) { return groups.flatMap(group => group.items.map(item => item.name)); }
});

test('the Overview is owner-only while Reports follows its own permission', () => {
  const names = groups => groups.flatMap(group => group.items.map(item => item.name));
  const everyone = names(nav.visiblePrimaryNavigation({sales:true}, () => true, () => true, false));
  assert.equal(everyone.includes('Overview'), false);
  assert.equal(everyone.includes('Business Reports'), false);
  assert.equal(everyone.includes('Sales'), true); // their own modules are unaffected
  const granted = names(nav.visiblePrimaryNavigation({reports:true}, () => true, () => true, false));
  assert.ok(granted.includes('Business Reports'));
  const owner = names(nav.visiblePrimaryNavigation(undefined, () => true, () => true, true));
  assert.ok(owner.includes('Overview'));
  assert.equal(owner.includes('Business Reports'), false);
  // Someone who can only do HR lands on HR, never on the owner's Overview.
  const hrOnly = module => module === 'hr';
  assert.equal(nav.firstAllowedHref({hr:true}, hrOnly, () => false, false), '/hr');
  assert.equal(nav.firstAllowedHref(undefined, () => false, () => false, false), '/support');
  assert.equal(nav.firstAllowedHref(undefined, hrOnly, () => false, true), '/dashboard');
});

test('the landing page is the first workspace, not the till, unless the till is all a person may open', () => {
  const all = Object.fromEntries(nav.PRIMARY_NAV_GROUPS.flatMap(g => g.items).filter(i => i.feature).map(i => [i.feature, true]));
  assert.equal(nav.firstAllowedHref(all, () => true, () => true, false), '/sales');
  assert.equal(nav.firstAllowedHref({ pos: true }, module => module === 'pos', () => false, false), '/pos');
  assert.equal(nav.firstAllowedHref(all, () => true, () => true, true), '/dashboard');
});

test('Undeposited Funds is its own Finance module: cashiers who bank their till cash reach it without Accounting', () => {
  const item = nav.PRIMARY_NAV_GROUPS.find(g => g.id === 'finance').items.find(i => i.name === 'Undeposited Funds');
  assert.equal(item.href, '/cash-management');
  assert.equal(item.module, 'cash');
  assert.ok(!nav.MODULE_NAV.accounting.some(link => link.href.includes('undeposited') || link.href.includes('cash-management')));
  const cashierTabs = nav.visibleModuleLinks('cash', p => p === 'cash_deposits:create').map(l => l.label);
  assert.deepEqual(plain(cashierTabs), ['Overview', 'Cash Collections', 'Retained Cash', 'Deposits', 'Approvals']);
  assert.ok(nav.visibleModuleLinks('cash', p => p === 'cash_deposits:update').some(l => l.label === 'Settings'));
});


test('Till Management is hidden unless NEXT_PUBLIC_FEATURE_TILL_MANAGEMENT is on', () => {
  const off = nav.MODULE_NAV.cash.map(l => l.href);
  assert.ok(!off.includes('/cash-management/tills') && !off.includes('/cash-management/reconciliation'));
  assert.equal(nav.MODULE_TITLES.cash.title, 'Undeposited Funds');
  const on = loadNav({ NEXT_PUBLIC_FEATURE_TILL_MANAGEMENT: 'true' });
  const hrefs = on.MODULE_NAV.cash.map(l => l.href);
  assert.ok(hrefs.includes('/cash-management/tills') && hrefs.includes('/cash-management/reconciliation'));
  assert.equal(on.PRIMARY_NAV_GROUPS.find(g => g.id === 'finance').items.find(i => i.module === 'cash').name, 'Cash Management');
});
