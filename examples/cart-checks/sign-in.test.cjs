const { test } = require('node:test');
const assert = require('node:assert/strict');
const { signIn } = require('./cart.cjs');
test('keep the saved cart and append guest items in order', () => {
  const guest = ['green', 'red'];
  const saved = ['blue'];
  assert.deepEqual(signIn(guest, saved), ['blue', 'green', 'red']);
  assert.deepEqual(saved, ['blue']);
  assert.deepEqual(guest, ['green', 'red']);
});
