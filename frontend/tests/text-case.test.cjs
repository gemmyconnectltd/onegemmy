const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const code = ts.transpileModule(fs.readFileSync(path.join(__dirname, '../src/lib/textCase.ts'), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText;
const v = {};
vm.runInNewContext(code, { exports: v });

test('product names print in Title Case, the same as the PDF receipt', () => {
  const cases = {
    'INYANGE TETRA FINO MILK': 'Inyange Tetra Fino Milk', 'paper bag size': 'Paper Bag Size', '250g HAMMER': '250g Hammer',
    'LED BULB 9W': 'LED Bulb 9W', 'bread of the day': 'Bread of the Day', 'QA-Paper A4': 'QA-Paper A4', 'HAMMER DRILL BS-2603': 'Hammer Drill BS-2603',
    'coca-cola 500ML': 'Coca-Cola 500ML', 'iPhone 15': 'iPhone 15', 'PlayStation 5': 'PlayStation 5', 'Nido milk powder': 'Nido Milk Powder',
    'Samsung SMART TV': 'Samsung Smart TV', '2LB HAMMER': '2LB Hammer', '': '',
  };
  for (const [input, expected] of Object.entries(cases)) assert.equal(v.titleCase(input), expected, input);
});
