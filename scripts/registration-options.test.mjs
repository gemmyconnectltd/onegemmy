import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

// A business onboarded in Super Admin must be described like one that set itself up in onboarding: the same stored values.
// The lists live in the backend (onboarding.py, served to the ERP's onboarding pages) and are mirrored in Super Admin.
const root = fileURLToPath(new URL('../', import.meta.url));
const onboarding = readFileSync(`${root}backend/app/modules/tenants/onboarding.py`, 'utf8');
const admin = readFileSync(`${root}super-admin/src/lib/registration.ts`, 'utf8');
const KEYS = new Set(['value', 'label', 'description']);
const block = (src, re, name) => { const m = src.match(re); assert.ok(m, `${name} not found`); return m[1]; };
const strings = (text) => [...text.matchAll(/"([^"]+)"/g)].map((x) => x[1]).filter((x) => !KEYS.has(x));
const backend = (name) => block(onboarding, new RegExp(`^${name} = (\\[[\\s\\S]*?\\n?\\])\\n`, 'm'), name);
const portal = (name) => block(admin, new RegExp(`export const ${name} = (\\[[\\s\\S]*?\\]);`), name);
const values = (text) => [...text.matchAll(/value: ?"([^"]+)"|"value": "([^"]+)"/g)].map((x) => x[1] ?? x[2]);
const pairs = (text) => [...text.matchAll(/value"?: ?"([^"]+)", "?label"?: ?"([^"]+)"/g)].map((x) => [x[1], x[2]]);

test('Super Admin onboarding stores the same values as self-service onboarding', () => {
  assert.deepEqual(values(portal('BUSINESS_TYPES')), values(backend('BUSINESS_TYPES')), 'BUSINESS_TYPES');
  for (const name of ['BUSINESS_CATEGORIES', 'EMPLOYEE_COUNTS', 'HEARD_ABOUT']) assert.deepEqual(strings(portal(name)), strings(backend(name)), name);
});

test('industries keep their stored value and show the same bracketed label everywhere', () => {
  const ours = pairs(backend('INDUSTRIES'));
  assert.deepEqual(pairs(portal('INDUSTRIES')), ours);
  assert.ok(ours.length > 10);
  for (const [value, label] of ours) assert.ok(label === value || label.startsWith(`${value} (`), `${value} → ${label}`);
});
