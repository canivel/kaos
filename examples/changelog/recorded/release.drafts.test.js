const test = require('node:test');
const assert = require('node:assert/strict');
const { releaseNotes } = require('./release');

test('excludes drafts from customer release notes', () => {
  const items = [
    { title: 'Available', status: 'shipped' },
    { title: 'Not ready', status: 'draft' },
    { title: 'Another update', status: 'shipped' },
  ];
  assert.deepEqual(releaseNotes(items), ['Available', 'Another update'],
    'KAOS_EXPECT:drafts_excluded_from_release_notes');
  assert.deepEqual(releaseNotes([{ title: 'Only draft', status: 'draft' }]), [],
    'KAOS_EXPECT:only_drafts_produce_empty_notes');
});
