import test from 'node:test';
import assert from 'node:assert/strict';
import { audit, check, violations } from './check-error-handling.mjs';

test('flags patterns that lose or leak error information', () => {
  assert.deepEqual(violations('setError(e instanceof Error ? e.message : "x")', 'frontend/src/a.tsx'), { 'drops-server-message': 1 });
  assert.deepEqual(violations('setError((e as { detail?: string })?.detail ?? "x")', 'frontend/src/a.tsx'), { 'ad-hoc-detail': 1 });
  assert.deepEqual(violations('toast("Something went wrong")', 'super-admin/src/a.tsx'), { 'generic-message': 1 });
  assert.deepEqual(violations('if (confirm("Delete?")) go()', 'frontend/src/a.tsx'), { 'browser-dialog': 1 });
  assert.deepEqual(violations('raise HTTPException(status_code=400)', 'backend/app/x.py'), { 'raw-http-exception': 1 });
  assert.deepEqual(violations('setError(apiErrorMessage(e, "Could not save the customer."))', 'frontend/src/a.tsx'), {});
  assert.deepEqual(violations('askConfirm({ title: "Delete?" })', 'frontend/src/a.tsx'), {});
});

test('existing code stays within its baseline and new code may not add more', async () => {
  assert.deepEqual(check(audit(), (await import('./error-handling-baseline.json', { with: { type: 'json' } })).default), []);
  assert.equal(check({ 'frontend/src/new.tsx': { 'ad-hoc-detail': 1 } }, {}).length, 1);
});
