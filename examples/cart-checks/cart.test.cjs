const { test } = require('node:test');
const assert = require('node:assert/strict');
const { signIn } = require('./cart.cjs');
test('restores the saved cart', () => {
  assert.deepEqual(signIn([], ['blue']), ['blue']);
});
