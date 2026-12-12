// Replay the three saved test files against both templates without editing the project.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const tests = [
  ['release.drafts.test.js', 'drafts_excluded_from_release_notes'],
  ['release.audience.test.js', 'internal_audience_excluded'],
  ['release.dedup.test.js', 'deduplicate_trimmed_eligible_titles'],
];
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'kaos-weekly-'));
const copy = (src, dst = src) => fs.copyFileSync(path.join(__dirname, 'recorded', src), path.join(dir, dst));
try {
  for (const [name] of tests) copy(name);
  for (const template of ['legacy.js', 'release.js']) {
    copy(template, 'release.js');
    console.log(template, require('./recorded/' + template).releaseNotes(require('./recorded/updates.json')));
    const result = spawnSync(process.execPath, ['--test', ...tests.map(([name]) => name)],
      { cwd: dir, encoding: 'utf8' });
    if (result.error) throw result.error;
    const expectedFailure = template === 'legacy.js';
    assert.equal(result.status, expectedFailure ? 1 : 0, result.stdout + result.stderr);
    for (const [name, label] of tests) {
      assert.equal(result.stdout.includes('KAOS_EXPECT:' + label), expectedFailure, result.stdout);
      console.log(name, expectedFailure ? 'caught the regression' : 'passed');
    }
  }
} finally {
  fs.rmSync(dir, { recursive: true, force: true });
}
