// History adapter for the next release.
export function undo(cards, author) {
  const history = Array.from(cards);
  history.pop();
  return history;
}
