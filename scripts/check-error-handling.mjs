// Guards the validation & error-handling standard (docs/ERROR_HANDLING.md).
//
// Counts patterns that lose or leak error information. Existing code is recorded in scripts/error-handling-baseline.json;
// a file may only go down, never up, so new code follows the standard and old code is migrated over time.
//
//   node scripts/check-error-handling.mjs            check (CI)
//   node scripts/check-error-handling.mjs --update   re-record the baseline after migrating code (counts may only fall)
import { readFileSync, readdirSync, writeFileSync, existsSync } from 'node:fs';
import { resolve, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

export const root = fileURLToPath(new URL('../', import.meta.url));
const BASELINE = resolve(root, 'scripts/error-handling-baseline.json');

const UI_RULES = {
  // `ApiError` is a plain object, not an Error: this drops the server's message and shows the fallback.
  'drops-server-message': /instanceof Error\s*\?\s*\w+\.message/g,
  // Hand-rolled extraction; use apiErrorMessage(e, fallback) so legacy shapes, references and generic words are handled.
  'ad-hoc-detail': /as \{ detail\?: string[^}]*\}\)\??\.detail/g,
  // Tells the person nothing about what happened or what to do.
  'generic-message': /["'`]Something went wrong[.!]?["'`]/g,
  // Browser dialogs block the page and can't be styled or announced; use askConfirm / toast (lib/feedback).
  'browser-dialog': /(?<![\w.])(?:window\.)?(?:alert|confirm|prompt)\(\s*["'`]/g,
};

const API_RULES = {
  // Use AppError subclasses (app/core/exceptions.py): one envelope, a stable code, readable words.
  'raw-http-exception': /raise HTTPException\(/g,
  // An exception's text can carry SQL, paths or other businesses' data: never send it to the client.
  'leaks-exception-text': /(?:Error|detail=|message=)\(?\s*str\((?:e|exc|err|error)\)\s*\)?/g,
};

export function violations(source, file) {
  const rules = { ...(file.startsWith('backend/') ? API_RULES : UI_RULES) };
  // The shop's ApiError extends Error, so its message is the server's.
  if (file.startsWith('ecommerce/')) delete rules['drops-server-message'];
  if (/\.test\.[tj]sx?$|\/tests?\//.test(file) || file.endsWith('lib/api/errors.ts')) return {};
  return Object.fromEntries(Object.entries(rules).map(([name, pattern]) => [name, [...source.matchAll(pattern)].length]).filter(([, n]) => n));
}

function walk(dir, ext) {
  if (!existsSync(dir)) return [];
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    if (entry.name === 'node_modules' || entry.name.startsWith('.')) return [];
    const path = resolve(dir, entry.name);
    return entry.isDirectory() ? walk(path, ext) : ext.test(entry.name) ? [path] : [];
  });
}

export function audit() {
  const files = [
    ...['frontend', 'super-admin', 'mobile', 'ecommerce'].flatMap((app) => walk(resolve(root, app, 'src'), /\.tsx?$/)),
    ...walk(resolve(root, 'backend/app'), /\.py$/),
  ];
  const result = {};
  for (const path of files) {
    const file = relative(root, path).replaceAll('\\', '/');
    const found = violations(readFileSync(path, 'utf8'), file);
    if (Object.keys(found).length) result[file] = found;
  }
  return result;
}

export function check(current, baseline) {
  return Object.entries(current).flatMap(([file, rules]) => Object.entries(rules)
    .filter(([name, n]) => n > (baseline[file]?.[name] ?? 0))
    .map(([name, n]) => `${file}: ${name} ${n} (allowed ${baseline[file]?.[name] ?? 0}). See docs/ERROR_HANDLING.md`));
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const current = audit();
  const baseline = existsSync(BASELINE) ? JSON.parse(readFileSync(BASELINE, 'utf8')) : {};
  if (process.argv.includes('--update')) {
    const grown = check(current, baseline);
    if (existsSync(BASELINE) && grown.length) { console.error('Refusing to raise the baseline:\n' + grown.join('\n')); process.exit(1); }
    const sorted = Object.fromEntries(Object.keys(current).sort().map((k) => [k, current[k]]));
    writeFileSync(BASELINE, JSON.stringify(sorted, null, 2) + '\n');
    console.log(`Baseline recorded: ${Object.keys(current).length} files with legacy patterns.`);
  } else {
    const problems = check(current, baseline);
    if (problems.length) { console.error(problems.join('\n')); process.exit(1); }
    const total = Object.values(current).reduce((sum, rules) => sum + Object.values(rules).reduce((a, b) => a + b, 0), 0);
    console.log(`Error-handling check passed (${total} legacy occurrences left to migrate).`);
  }
}
