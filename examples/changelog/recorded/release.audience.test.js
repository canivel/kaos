const test = require('node:test');
const assert = require('node:assert/strict');
const { releaseNotes } = require('./release');

test('excludes internal updates while treating missing audience as public', () => {
  const items = [
    { title: 'Public', status: 'shipped', audience: 'public' },
    { title: 'Internal', status: 'shipped', audience: 'internal' },
    { title: 'Default public', status: 'shipped' },
    { title: 'Public draft', status: 'draft', audience: 'public' },
  ];
  assert.deepEqual(releaseNotes(items), ['Public', 'Default public'],
    'KAOS_EXPECT:internal_audience_excluded');
  assert.deepEqual(releaseNotes([{ title: 'Internal only', audience: 'internal' }]), [],
    'KAOS_EXPECT:internal_only_notes_empty');
});
