// History adapter for the next release.
export function undo(cards, author) {
  const history = Array.from(cards);
  const index = history.findLastIndex(card => card.author === author);
  if (index !== -1) history.splice(index, 1);
  return history;
}
