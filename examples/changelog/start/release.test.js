const test = require('node:test');
const assert = require('node:assert/strict');
const { releaseNotes } = require('./release');

test('returns the headline', () => {
  const item = { title: 'Offline maps', status: 'shipped' };
  assert.deepEqual(releaseNotes([item]), ['Offline maps']);
});
