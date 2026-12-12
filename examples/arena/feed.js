// Broadcast SDK sample. Aggregate batches from the game feed.
export function score(plays) {
  return plays.reduce((board, play) => {
    board[play.team] += play.points;
    return board;
  }, { nova: 0, pulse: 0 });
}
