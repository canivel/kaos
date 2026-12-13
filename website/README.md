# Kaos website

[www.kaosharness.com](https://www.kaosharness.com/) runs on the
`kaos-harness` Vercel project. The root domain redirects to www. This is a
static site with no build, tracking, third-party scripts or remote fonts.

Run locally from the repository root with
`npx serve website -l 4173`. Open
[localhost:4173](http://localhost:4173). Use a server that supports HTTP byte ranges to test chapter seeking.
Vercel serves the same pages with clean URLs and handles the short links
`/docs`, `/github` and `/releases`.

From the linked `website/` folder, use `npx vercel` for a preview or
`npx vercel --prod` to publish. Keep the framework preset on Other.

## Updating the site

- The shared header and footer are in each HTML file. The complete logo is
  `assets/kaos-wordmark.svg`. The K mark is in
  `assets/kaos.svg` and `favicon.svg`. The social preview is `assets/social.jpg`.
- The memory illustration uses `assets/project-memory.webp`. Its animated path
  in `index.html` follows the connections in the image. Check the expanded
  section with the keyboard and reduced motion enabled.
- `weave.js` draws the homepage trefoil with WebGL 2. Check drag, pause,
  reduced motion, the static fallback (`assets/weave.jpg`) and mobile scrolling.
- `site.js` handles navigation, the recording chapters, the interactive gateway replay and
  copying install commands.
- The [leaderboard](https://www.kaosharness.com/#benchmarks) follows the hero.
  It shows [fix retention](https://www.kaosharness.com/?area=retention#benchmarks),
  [bug fixing](https://www.kaosharness.com/?area=fixes#benchmarks),
  [speed](https://www.kaosharness.com/?area=time#benchmarks) and
  [estimated cost](https://www.kaosharness.com/?area=cost#benchmarks).
  Each harness has one row. The first two views group percentages by model.
  A dash means the pairing was not tested. Select a percentage to inspect each task.
  For speed and cost, average the two Kaos runs with sample checks and compare them
  with the single Claude Code run. Show the two earlier Kaos shell runs separately
  on the evidence page. Use full precision before rounding times and US cents.
- After updating the [archive](../benchmarks/branch_retention/README.md) or the timing data,
  run `node scripts/leaderboard.cjs` from the repository root. Commit the resulting
  static tables in `website/index.html`. Keep the JSON files under
  `assets/retention-*` in sync with the archive. The twelve-project data comes from
  `extended.json` and `extended.py` (export `CASES` to `retention-projects.json`).
  Keep the original run IDs in `retention.js` so older links still work. Run `node --test website/tests/*.cjs`.
- The timing chart in `index.html` uses the [verified trial data](../benchmarks/terminal_bench/dev/speed-2026-12-12.results.json).
  Each `data-seconds` list gives total, logs, async and Vim times in that order. The Kaos row averages the two sample runs.
  Keep the static totals, bar widths, captions, evidence tables and root README
  consistent. Test every task button with reduced motion enabled.
- Keep the limits of each comparison alongside its results. Use registered
  runs in `benchmarks/terminal_bench/dev/`. Include negative results and
  distinguish unknowns from measured outcomes. No benchmark score is claimed.
- Check current GitHub release assets before linking to binaries. The install
  page uses the stable names on the latest release. Test all four downloads. Update the version and release notes link when a release ships.
- The desktop guide links to the released tag. Update it alongside the release notes.

## Desktop recordings

The [Arena recording](../examples/arena/README.md) follows two corrections with GPT and a fresh conversation with local Qwen. The landscape and portrait cuts run for 2 minutes 35 seconds. Keep the posters, MP4s, English captions, chapter times and recording notes aligned. The gateway replay reads mock provider call counts from `assets/gateway.json`. Regenerate them with `node examples/gateway/replay.js > website/assets/gateway.json`. The scoreboard replay reads the recorded test results. Regenerate them from the repository root with `node examples/arena/replay.js > website/assets/arena.json`. The [previous two-app example](../examples/two-apps/README.md) remains available.

The [team recording](../examples/team-board/README.md) runs for 2 minutes 36 seconds. It uses two checkouts and a committed test. Keep both cuts, posters, team.vtt and chapter times aligned. Each player has independent controls. Starting one pauses the other.

[Parallel agents](https://youtu.be/jOm61-NxBro) uses one 107-second landscape recording at all breakpoints. The player loads YouTube on demand and includes a local MP4, captions, speed and chapter controls. Run `node --test website/tests/player.test.cjs` from the project root. When updating the retention experiment, copy the fixtures and results from `benchmarks/branch_retention/` to `website/assets/retention-{fixtures,results,fresh,followup,gpt,extended}.json`. The tests compare the copies to their source.
