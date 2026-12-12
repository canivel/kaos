// Broadcast SDK sample. Aggregate batches from the game feed.
export function score(plays) {
  const board = { nova: 0, pulse: 0 };
  const seen = new Set();
  for (const play of plays) {
    if (play.void) continue;
    if (play.id != null) {
      if (seen.has(play.id)) continue;
      seen.add(play.id);
    }
    board[play.team] += play.points;
  }
  return board;
}
