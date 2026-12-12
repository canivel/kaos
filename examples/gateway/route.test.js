import test from 'node:test';
import assert from 'node:assert/strict';
import { route } from './route.js';

test('only explicitly public prompts fall back to the cloud on timeout', async () => {
  const timeout = Object.assign(new Error('local timeout'), { code: 'TIMEOUT' });
  const local = async () => { throw timeout; };
  const sent = [];
  const cloud = async prompt => { sent.push(prompt); return 'cloud response'; };

  for (const request of [{ prompt: 'private prompt', private: true }, { prompt: 'unclassified prompt' }]) {
    await assert.rejects(route(request, local, cloud), error => error === timeout,
      'KAOS_EXPECT:private_timeout_is_returned');
  }
  assert.deepEqual(sent, [], 'KAOS_EXPECT:private_prompts_never_sent');

  assert.equal(await route({ prompt: 'public prompt', private: false }, local, cloud), 'cloud response',
    'KAOS_EXPECT:public_timeout_falls_back');
  assert.deepEqual(sent, ['public prompt'], 'KAOS_EXPECT:only_public_prompt_sent');
});

test('local success and non-timeout failures do not use the cloud', async () => {
  const sent = [];
  const cloud = async prompt => { sent.push(prompt); };
  const failure = new Error('local failure');
  assert.equal(await route({ prompt: 'hello', private: true }, async () => 'local response', cloud),
    'local response', 'KAOS_EXPECT:local_success_preserved');
  await assert.rejects(route({ prompt: 'hello', private: false }, async () => { throw failure; }, cloud),
    error => error === failure, 'KAOS_EXPECT:non_timeout_preserved');
  assert.deepEqual(sent, [], 'KAOS_EXPECT:no_unnecessary_cloud_calls');
});
