const test = require('node:test');
const assert = require('node:assert/strict');
const { recipients } = require('./digest');

test('trims names and preserves delivery order', () => {
  assert.deepEqual(recipients([
    { name: ' Iris ', subscribed: true },
    { name: ' Maya ', subscribed: true }
  ]), ['Iris', 'Maya']);
});
