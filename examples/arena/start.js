export function score(plays) {
  const totals = { nova: 0, pulse: 0 };
  for (const play of plays) {
    totals[play.team] += play.points;
  }
  return totals;
}
