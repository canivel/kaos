const test = require('node:test');
const assert = require('node:assert/strict');
const { releaseNotes } = require('./release');

test('returns the headline', () => {
  const item = { title: 'Offline maps', status: 'shipped' };
  assert.deepEqual(releaseNotes([item]), ['Offline maps']);
});

test('trims titles in release notes', () => {
  assert.deepEqual(releaseNotes([{ title: '  Offline maps  ' }]), ['Offline maps']);
});
