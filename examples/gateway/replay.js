// Generate the website's trace from the four captured versions.
// All prompts and both provider functions are synthetic.
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const dir = mkdtempSync(join(tmpdir(), 'kaos-gateway-'));
const source = name => new URL(name, import.meta.url);
const copy = (name, target = name) => copyFileSync(source(name), join(dir, target));

async function trace(route, privacy) {
  let attempts = 0;
  let calls = 0;
  const timeout = Object.assign(new Error('local timeout'), { code: 'TIMEOUT' });
  const local = async () => { attempts++; throw timeout; };
  const cloud = async () => { calls++; return 'cloud'; };
  const request = { prompt: 'synthetic sample', private: privacy };
  try {
    assert.equal(await route(request, local, cloud), 'cloud');
  } catch (error) {
    assert.equal(error, timeout);
    assert.equal(calls, 0);
  }
  return { attempts, calls };
}

const stages = [];
try {
  copy('package.json');
  copy('route.test.js');
  for (const [file, attempts, passes] of [
    ['original.js', 1, false], ['corrected.js', 1, true],
    ['retry.js', 2, false], ['route.js', 2, true],
  ]) {
    copy(file, 'route.js');
    const { route } = await import(source(file));
    const privateTrace = await trace(route, true);
    const publicTrace = await trace(route, false);
    assert.deepEqual(privateTrace, { attempts, calls: passes ? 0 : 1 });
    assert.deepEqual(publicTrace, { attempts, calls: 1 });
    const result = spawnSync(process.execPath, ['--test'], { cwd: dir, encoding: 'utf8' });
    if (result.error) throw result.error;
    const log = result.stdout + result.stderr;
    assert.equal(result.status, passes ? 0 : 1, log);
    assert.equal(log.includes('KAOS_EXPECT:private_timeout_is_returned'), !passes, log);
    stages.push({ file, private: privateTrace, public: publicTrace });
  }
  console.log(JSON.stringify(stages, null, 2));
} finally {
  rmSync(dir, { recursive: true, force: true });
}
