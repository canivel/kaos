import test from 'node:test';
import assert from 'node:assert/strict';
import { score } from './score.js';

test('excludes void plays without consuming their IDs', () => {
  const plays = [
    { id: 0, team: 'nova', points: 10, void: true },
    { id: 0, team: 'nova', points: 3 },
    { team: 'pulse', points: 7, void: true },
    { team: 'pulse', points: 2, void: false },
    { id: 'other', team: 'pulse', points: 4 },
    { id: 'other', team: 'pulse', points: 4, void: true },
  ];

  assert.deepEqual(score(plays), { nova: 3, pulse: 6 },
    'KAOS_EXPECT:void_plays_never_score');
});
