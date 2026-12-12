// Each card has { id, author, text }. Return a new array.
export function undo(cards, author) {
  const index = cards.findLastIndex(card => card.author === author);
  if (index === -1) return cards.slice();
  return [...cards.slice(0, index), ...cards.slice(index + 1)];
}
