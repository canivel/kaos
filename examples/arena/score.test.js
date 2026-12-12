import test from 'node:test';
import assert from 'node:assert/strict';
import { score } from './score.js';

test('scores each identified play once, including ID zero', () => {
  const plays = [
    { id: 0, team: 'nova', points: 3 },
    { id: 'p2', team: 'pulse', points: 2 },
    { id: 0, team: 'nova', points: 3 },
    { id: 'p2', team: 'pulse', points: 2 },
    { team: 'nova', points: 1 },
    { team: 'nova', points: 1 },
  ];

  assert.deepEqual(score(plays), { nova: 5, pulse: 2 },
    'KAOS_EXPECT:replayed_ids_score_once');
});
