const assert = require('node:assert/strict');
const { test } = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const ts = require('typescript');

// The age labels are plain functions in the shared cash components file; read them from the source so the wording stays tested.
const source = fs.readFileSync(path.join(__dirname, '../src/components/cash/shared.tsx'), 'utf8');
const grab = name => new Function(`return ${ts.transpile(source.match(new RegExp(`export const ${name} = ([^;]+);`))[1])}`)();

test('a case or batch age reads "Today", "1 day", "3 days" and never "Today old"', () => {
  const daysLabel = grab('daysLabel');
  assert.equal(daysLabel(0), 'Today');
  assert.equal(daysLabel(1), '1 day');
  assert.equal(daysLabel(3), '3 days');
  const agoLabel = grab('agoLabel');
  assert.equal(agoLabel(0), 'today');
  assert.equal(agoLabel(2), '2 days ago');
  assert(!/\b(old|ago)\b/.test(daysLabel(0)));
});
