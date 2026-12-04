import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

// A business onboarded in Super Admin must be described like one that signed up itself: same option lists.
const root = fileURLToPath(new URL('../', import.meta.url));
const signup = readFileSync(`${root}frontend/src/app/(auth)/register/page.tsx`, 'utf8');
const admin = readFileSync(`${root}super-admin/src/lib/registration.ts`, 'utf8');
const list = (src, name) => {
  const m = src.match(new RegExp(`const ${name} = (\\[[\\s\\S]*?\\]);`));
  assert.ok(m, `${name} not found`);
  return [...m[1].matchAll(/"([^"]+)"/g)].map((x) => x[1]);
};

test('onboarding offers the same choices as the public signup form', () => {
  for (const name of ['BUSINESS_TYPES', 'INDUSTRIES', 'BUSINESS_CATEGORIES', 'EMPLOYEE_COUNTS', 'HEARD_ABOUT']) {
    assert.deepEqual(list(admin, name), list(signup, name), name);
  }
});
