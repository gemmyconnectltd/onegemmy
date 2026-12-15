const assert = require('node:assert/strict');
const {test} = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
function load(file, requireModule) {
  const source = fs.readFileSync(path.join(__dirname, '../src/lib', file), 'utf8');
  const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
  const exports = {};
  vm.runInNewContext(code, {exports, require: requireModule});
  return exports;
}
const navigation = load('navigation.ts', name => { if (name === './features') return { tillManagementEnabled: false };
  assert.equal(name, 'lucide-react');
  return new Proxy({}, {get: (_, key) => key});
});
const sidebar = load('sidebarNavigation.ts', name => {
  assert.equal(name, './navigation');
  return navigation;
});

const enabled = Object.fromEntries(navigation.PRIMARY_NAV_GROUPS.flatMap(g => g.items).filter(i => i.feature).map(i => [i.feature, true]));
const hrefs = groups => Array.from(groups.flatMap(g => g.items).map(i => i.href));
test('all menus omit disabled modules, unavailable business features, and unauthorized administration', () => {
  const groups = sidebar.sidebarPrimaryNavigation({...enabled, manufacturing:false}, m => !['inventory','expenses','debts','accounting'].includes(m), () => false, false);
  const links=hrefs(groups);
  for(const href of ['/inventory','/expenses','/debts','/accounting','/manufacturing','/settings/users','/dashboard','/reports']) assert(!links.includes(href),href);
  assert(!links.some(href=>href.startsWith('/manufacturing/')), 'manufacturing areas');
  assert(links.includes('/sales'));
  assert(links.includes('/pos'));
  assert(links.includes('/support'));
  assert(groups.every(g=>g.items.length>0));
});
test('unknown entitlements never flash business modules into navigation', () => {
  const links=hrefs(sidebar.sidebarPrimaryNavigation(undefined,()=>true,()=>true,false));
  assert(!links.includes('/inventory')&&!links.includes('/sales')&&!links.includes('/pos'));
});
test('owners still obey disabled business features; secondary menus obey resource grants', () => {
  assert(!hrefs(sidebar.sidebarPrimaryNavigation({...enabled,inventory:false},()=>true,()=>true,true)).includes('/inventory'));
  assert.equal(sidebar.sidebarModuleLinks('inventory',()=>true,false).length,0);
  assert.equal(sidebar.sidebarModuleLinks('procurement',()=>false,true).some(i=>i.requires),false);
  assert.equal(navigation.firstAllowedHref({...enabled,sales:false},()=>false,()=>false,false),'/support');
  assert.equal(navigation.firstAllowedHref(enabled,m=>m==='sales',()=>false,false),'/sales');
});

test('disabled service subfeatures are absent and fallback landing cannot loop through appointments', () => {
  const features={services:true,appointments:false,queue:false};
  const links=sidebar.sidebarModuleLinks('services',()=>true,true,features);
  assert(!links.some(i=>['/services/appointments','/services/calendar','/services/walk-ins'].includes(i.href)));
  assert.equal(navigation.firstAllowedHref(features,m=>m==='services',()=>true,false),'/services/catalog');
});

test('manufacturing is its own section, grouped by what people do, one row per real page', () => {
  const groups = navigation.PRIMARY_NAV_GROUPS.filter(g => g.id === 'manufacturing');
  assert(!navigation.PRIMARY_NAV_GROUPS.some(g => String(g.id).startsWith('mfg-')));  // one Manufacturing group, no sub-headings
  assert.equal(JSON.stringify(groups.flatMap(g => g.items.map(i => i.href))), JSON.stringify(['/manufacturing/dashboard','/manufacturing/work-orders',
    '/manufacturing/bom','/manufacturing/materials','/manufacturing/sources','/manufacturing/quality','/manufacturing/cost-rates','/manufacturing/analytics','/manufacturing/settings']));
  assert(!navigation.PRIMARY_NAV_GROUPS.find(g => g.id === 'operations').items.some(i => i.module === 'manufacturing'));
  const areas = new Set(navigation.MODULE_NAV.manufacturing.map(i => i.group));
  assert.equal(JSON.stringify([...areas]), JSON.stringify(['Overview','Production','Recipes','Materials','Resources','Quality','Reports','Costing','Settings']));
  // Pages of workflows a business hasn't switched on stay out of the menu; they appear once switched on.
  const on = { manufacturing: true }, visible = f => navigation.visiblePrimaryNavigation(f, () => true, () => true, true).flatMap(g => g.items.map(i => i.href));
  assert(!visible(on).includes('/manufacturing/cost-rates'));
  assert(visible({ ...on, mfg_conversion_costing: true }).includes('/manufacturing/cost-rates'));
  // An area's pages light up its row, and its tab bar lists only that area's pages.
  const production = groups[0].items.find(i => i.href === '/manufacturing/work-orders');
  assert(['/manufacturing/planning','/manufacturing/execution','/manufacturing/schedule'].every(p => navigation.isPrimaryActive(p, production)));
  // A person without the costing permission doesn't see Production Costing even when it is on.
  const noCost = navigation.visiblePrimaryNavigation({ ...on, mfg_conversion_costing: true }, () => true, p => p !== 'costing:read', false).flatMap(g => g.items.map(i => i.href));
  assert(!noCost.includes('/manufacturing/cost-rates'));
  // Every manufacturing page is its own main-sidebar row: there is no tab bar to reach pages from.
  assert(navigation.AREA_MODULES.has('manufacturing'));
});
