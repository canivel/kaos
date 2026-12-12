// Each card has { id, author, text }. Return a new array.
export function undo(cards, author) {
  return cards.slice(0, -1);
}
