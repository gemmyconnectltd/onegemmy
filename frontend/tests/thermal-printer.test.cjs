const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const dir = path.join(__dirname, '../src/lib/printers');
const compile = file => ts.transpileModule(fs.readFileSync(path.join(dir, file), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
function load(file, context = {}) {
  const exports = {};
  vm.runInNewContext(compile(file), { exports, Uint8Array, Uint8ClampedArray, ...context, require: name => name === './escpos' ? escpos : require(name) });
  return exports;
}
const escpos = load('escpos.ts');
const { buildReceipt, buildTestPage } = load('receiptEscpos.ts');

// Printed text only: the ESC/POS commands used by the builder are removed, leaving the lines that reach the paper.
const COMMANDS = /\x1b@|\x1b[aEd][\s\S]|\x1d![\s\S]|\x1dVB\x00|\x1d\(k[\s\S]{2}[\s\S]*?(?=\x1d\(k|\n|$)/g;
const printed = bytes => Buffer.from(bytes).toString('latin1').replace(COMMANDS, '').split('\n');

test('text is reduced to characters every printer code page shows', () => {
  assert.equal(escpos.toPrintable('Café — 2 × crème · 5€'), 'Cafe - 2 x creme - 5EUR');
  assert.equal(escpos.toPrintable('日本'), '??');
});

test('lines wrap at words and never pass the paper width', () => {
  const lines = escpos.wrap('Premium long grain basmati rice imported family pack', 32);
  assert(lines.every(l => l.length <= 32));
  assert.equal(lines.join(' '), 'Premium long grain basmati rice imported family pack');
  assert.deepEqual(Array.from(escpos.wrap('x'.repeat(40), 32)), ['x'.repeat(32), 'x'.repeat(8)]);
  const [row] = escpos.columns('Total', 'RWF 12,500', 32);
  assert.equal(row.length, 32);
  assert(row.startsWith('Total') && row.endsWith('RWF 12,500'));
  const long = escpos.columns('A very long product description that wraps', 'RWF 1,250,000', 32);
  assert(long.every(l => l.length <= 32));
  assert(long[long.length - 1].endsWith('RWF 1,250,000'));
});

const sale = {
  orderId: 'SALE-0102', payment: 'cash', customerName: 'Aline Uwase', customerTin: '123456789', cashierName: 'Jean', notes: '',
  items: [
    { id: '1', name: 'Inyange milk 500ml fresh pasteurised', price: 800, qty: 3, discount: 0, emoji: '' },
    { id: '2', name: 'Bread', price: 1500, qty: 1, discount: 200, emoji: '', variant_attributes: { Size: 'Large' } },
  ],
  subtotal: 3900, discount: 200, tax: 564.41, total: 3700, vatExclusive: false, cashGiven: '5000', change: 1300,
  amountPaid: 3700, balanceDue: 0, timestamp: new Date('2026-12-05T10:00:00Z'),
};
const business = { name: 'Kigali Fresh Market', address: 'KG 7 Ave', city: 'Kigali', country: 'Rwanda', phone: '+250 788 000 000', tin: '100200300', vat_number: 'VAT-1' };
const options = extra => ({ paper: '58mm', money: v => `RWF ${v.toLocaleString('en-US')}`, dateTime: () => '05/12/2026, 12:00', paymentLabel: m => ({ cash: 'Cash' })[m] ?? m, receiptTitle: 'Receipt for SALE-0102', vatEnabled: true, ...extra });

test('a 58 mm receipt prints the saved sale within 32 columns', () => {
  const lines = printed(buildReceipt(sale, business, options()));
  const text = lines.join('\n');
  // Double-width lines hold 16 characters; every other line 32.
  assert(lines.every(l => l.length <= 32), lines.filter(l => l.length > 32).join(' | '));
  for (const expected of ['RECEIPT', 'Receipt for SALE-0102', 'Cashier: Jean', 'Customer: Aline Uwase', 'TIN: 100200300', 'VAT No: VAT-1', 'Size: Large', 'Cash', 'Powered by Pesaa'])
    assert(text.includes(expected), expected);
  assert.match(text, /3 x RWF 800 +RWF 2,400/);
  assert.match(text, /TOTAL +RWF 3,700/);
  assert.match(text, /VAT \(included\) +RWF 564\.41/);
  assert.match(text, /Change +RWF 1,300/);
  assert.match(text, /Discount +-RWF 200/);
});

test('printer settings hide customer and VAT details and use the custom header and footer', () => {
  const text = printed(buildReceipt(sale, business, options({ showCustomer: false, showTax: false, header: 'Open daily 7am-9pm', footer: 'Murakoze!' }))).join('\n');
  assert(!text.includes('Aline Uwase'));
  assert(!text.includes('VAT'));
  assert(text.includes('Open daily 7am-9pm'));
  assert(text.includes('Murakoze!'));
  assert(!text.includes('Thank you for shopping'));
});

test('a credit sale prints the balance due instead of change, and VAT is left out when VAT is off', () => {
  const text = printed(buildReceipt({ ...sale, amountPaid: 1000, balanceDue: 2700, dueDate: '2026-12-20' }, business, options({ vatEnabled: false }))).join('\n');
  assert.match(text, /Balance due +RWF 2,700/);
  assert.match(text, /Due date +2026-12-20/);
  assert(!text.includes('Change'));
  assert(!text.includes('VAT'));
});

test('the QR code and logo are only sent when asked for', () => {
  const plain = Buffer.from(buildReceipt(sale, business, options())).toString('latin1');
  assert(!plain.includes('\x1d(k') && !plain.includes('\x1dv0'));
  const logo = escpos.toRaster(new Uint8ClampedArray(10 * 2 * 4).fill(0).map((_, i) => i % 4 === 3 ? 255 : 0), 10, 2);
  assert.equal(logo.width, 16);
  assert.equal(logo.data[0], 0xff);
  assert.equal(logo.data[1], 0xc0);
  const rich = Buffer.from(buildReceipt(sale, business, options({ qrData: 'SALE-0102', logo }))).toString('latin1');
  assert(rich.includes('\x1d(k') && rich.includes('SALE-0102'));
  assert(rich.includes('\x1dv0'));
});

test('the test page shows the paper width edge to edge', () => {
  const lines = printed(buildTestPage('58mm', 'P58E', 'Kigali Fresh Market'));
  assert(lines.includes('12345678901234567890123456789012'));
  assert(lines.every(l => l.length <= 32));
});

test('each branch keeps one default printer, and removing it hands the role on', () => {
  const data = new Map();
  const window = { localStorage: { getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, v) }, addEventListener() {} };
  const store = load('store.ts', { window });
  const printer = (id, branchId, extra = {}) => ({ ...store.PRINTER_DEFAULTS, id, name: id, connection: 'bluetooth', deviceKey: id, deviceName: id, branchId, branchName: branchId, terminal: '', createdAt: `2026-12-05T10:00:0${id.slice(-1)}Z`, ...extra });
  store.savePrinter('t', printer('p1', 'b1'));
  store.savePrinter('t', printer('p2', 'b1'));
  store.savePrinter('t', printer('p3', 'b2'));
  let all = store.listPrinters('t');
  assert.deepEqual(Array.from(all.filter(p => p.isDefault).map(p => p.id)), ['p1', 'p3']);
  store.savePrinter('t', { ...all[1], isDefault: true });
  all = store.listPrinters('t');
  assert.deepEqual(Array.from(all.filter(p => p.isDefault).map(p => p.id)), ['p2', 'p3']);
  assert.deepEqual(Array.from(store.printersFor(all, 'b1').map(p => p.id)), ['p2', 'p1']);
  store.removePrinter('t', 'p2');
  assert.deepEqual(Array.from(store.listPrinters('t').filter(p => p.isDefault).map(p => p.id)), ['p1', 'p3']);
  assert.equal(store.listPrinters('other').length, 0);  // each business keeps its own printers
});

test('a split sale prints "Split" with each method and amount, not just the first method', () => {
  const split = { ...sale, total: 10000, amountPaid: 10000, change: 0, tenders: [{ method: 'cash', amount: 8000 }, { method: 'bank', amount: 2000 }] };
  const text = printed(buildReceipt(split, business, options({ paymentLabel: m => ({ cash: 'Cash', bank: 'Bank' })[m] ?? m }))).join('\n');
  assert.match(text, /Payment +Split/);
  assert.match(text, /Cash +RWF 8,000/);
  assert.match(text, /Bank +RWF 2,000/);
  assert.doesNotMatch(text, /Payment +Cash/);
});
