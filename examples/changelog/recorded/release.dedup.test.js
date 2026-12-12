const test = require('node:test');
const assert = require('node:assert/strict');
const { releaseNotes } = require('./release');

test('keeps the first eligible occurrence of each trimmed title', () => {
  const items = [
    { title: 'Hidden first', status: 'draft' },
    { title: '  Alpha  ' },
    { title: 'Beta', audience: 'internal' },
    { title: 'Hidden first' },
    { title: 'Beta' },
    { title: 'Alpha' },
    { title: ' Beta ' },
  ];

  assert.deepEqual(releaseNotes(items), ['Alpha', 'Hidden first', 'Beta'],
    'KAOS_EXPECT:deduplicate_trimmed_eligible_titles');
});
