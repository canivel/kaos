// Reproduce the handoff with two local clones. No network or model required.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const root = mkdtempSync(join(tmpdir(), 'kaos-board-'));
const remote = join(root, 'board.git');
const mia = join(root, 'Mia');
const leo = join(root, 'Leo');
const copy = (folder, file, dest = file) =>
  copyFileSync(new URL(file, import.meta.url), join(folder, dest));

function git(cwd, ...args) {
  return execFileSync('git', ['-c', 'user.name=Mia', '-c', 'user.email=mia@example.invalid',
    '-c', 'commit.gpgsign=false', ...args], { cwd, encoding: 'utf8' }).trim();
}

function verify(cwd, label, passes) {
  const result = spawnSync(process.execPath, ['--test', 'board.test.js'], { cwd, encoding: 'utf8' });
  if (result.error) throw result.error;
  const output = result.stdout + result.stderr;
  assert.equal(result.status, passes ? 0 : 1, output);
  assert.equal(output.includes('KAOS_EXPECT:undo_own_latest_card'), !passes, output);
  console.log(label, passes ? '· test passed' : '· test caught the wrong deletion');
}

try {
  git(root, 'init', '-q', '--bare', '-b', 'main', remote);
  git(root, 'init', '-q', '-b', 'main', mia);
  copy(mia, 'original.js', 'board.js');
  copy(mia, 'package.json');
  git(mia, 'add', 'board.js', 'package.json');
  git(mia, 'commit', '-qm', 'Initial board');
  git(mia, 'push', '-q', remote, 'main');
  git(root, 'clone', '-q', remote, leo);

  copy(mia, 'board.test.js');
  verify(mia, 'Mia before the fix', false);
  copy(mia, 'mia.js', 'board.js');
  verify(mia, 'Mia after the fix', true);
  git(mia, 'add', 'board.js', 'board.test.js');
  git(mia, 'commit', '-qm', 'Undo the current author’s latest card');
  git(mia, 'push', '-q', remote, 'main');
  git(leo, 'pull', '-q', '--ff-only');
  assert.equal(git(leo, 'rev-parse', 'HEAD'), git(mia, 'rev-parse', 'HEAD'));
  verify(leo, 'Leo after pulling', true);
  copy(leo, 'history.js', 'board.js');
  verify(leo, 'Leo with the new adapter', false);
  copy(leo, 'board.js');
  verify(leo, 'Leo after the repair', true);
  assert.deepEqual(readFileSync(join(leo, 'board.test.js')), readFileSync(join(mia, 'board.test.js')));

  const { undo } = await import('./board.js');
  const cards = [{ author: 'Mia', text: 'Design review' }, { author: 'Leo', text: 'Launch plan' }];
  for (const author of ['Mia', 'Leo']) {
    assert.deepEqual(undo(cards, author), cards.filter(card => card.author !== author));
  }
  console.log('Both authors can undo their own card. The test file is unchanged.');
} finally {
  rmSync(root, { recursive: true, force: true });
}
