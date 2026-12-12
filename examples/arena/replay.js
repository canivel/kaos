// Run each recorded scorer against the exact assertions that KAOS learned.
// Test an isolated copy so this command never changes the checkout.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const source = name => new URL(name, import.meta.url);
const plays = JSON.parse(readFileSync(source('plays.json'), 'utf8'));
const tests = [
  ['score.test.js', 'replayed_ids_score_once'],
  ['score-void.test.js', 'void_plays_never_score']
];
const dir = mkdtempSync(join(tmpdir(), 'kaos-arena-'));
const copy = (file, dest = file) => copyFileSync(source(file), join(dir, dest));
const results = [];
try {
  copy('package.json');
  for (const [file] of tests) copy(file);
  for (const [file, nova, once, excludeVoid] of [
    ['start.js', 102, false, false],
    ['once.js', 100, true, false],
    ['both.js', 98, true, true],
    ['feed.js', 102, false, false],
    ['score.js', 98, true, true],
  ]) {
    copy(file, 'score.js');
    const { score } = await import(source(file));
    const total = score(plays);
    assert.deepEqual(total, { nova, pulse: 99 });
    const result = spawnSync(process.execPath, ['--test', '--test-reporter=tap'], { cwd: dir, encoding: 'utf8' });
    if (result.error) throw result.error;
    const output = result.stdout + result.stderr;
    assert.equal(result.status, once && excludeVoid ? 0 : 1, output);
    assert.match(output, /^1\.\.2$/m);
    const passed = tests.map(([, marker]) => !output.includes('KAOS_EXPECT:' + marker));
    assert.match(output, new RegExp('^# fail ' + passed.filter(ok => !ok).length + '$', 'm'));
    assert.deepEqual(passed, [once, excludeVoid], output);
    results.push({ file, ...total, passed });
  }
  console.log(JSON.stringify(results, null, 2));
} finally {
  rmSync(dir, { recursive: true, force: true });
}
