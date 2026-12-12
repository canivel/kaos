import test from 'node:test';
import assert from 'node:assert/strict';
import { undo } from './board.js';

test('undo removes the author’s most recent card without changing the board', () => {
  const cards = [
    { id: 1, author: 'Mia', text: 'First' },
    { id: 2, author: 'Mia', text: 'Second' },
    { id: 3, author: 'Leo', text: 'Third' },
  ];
  const result = undo(cards, 'Mia');
  assert.deepEqual(result, [cards[0], cards[2]], 'KAOS_EXPECT:undo_own_latest_card');
  assert.equal(cards.length, 3, 'KAOS_EXPECT:undo_preserves_original_board');
});

test('undo leaves cards intact when the author has none', () => {
  const cards = [{ id: 1, author: 'Leo', text: 'Only card' }];
  const result = undo(cards, 'Mia');
  assert.deepEqual(result, cards, 'KAOS_EXPECT:undo_missing_author_noop');
  assert.notStrictEqual(result, cards, 'KAOS_EXPECT:undo_returns_new_array');
  assert.deepEqual(undo([], 'Mia'), [], 'KAOS_EXPECT:undo_empty_board');
});
