export function score(plays) {
  const totals = { nova: 0, pulse: 0 };
  const seen = new Set();
  for (const play of plays) {
    if (play.void) continue;
    if (play.id != null) {
      if (seen.has(play.id)) continue;
      seen.add(play.id);
    }
    totals[play.team] += play.points;
  }
  return totals;
}
