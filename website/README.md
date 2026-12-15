# Kaos website

[www.kaosharness.com](https://www.kaosharness.com/) runs on the
`kaos-harness` Vercel project. The root domain redirects to www. This is a
static site with no build, tracking, third-party scripts or remote fonts.

Run locally from the repository root with
`npx serve website -l 4173`. Open
[localhost:4173](http://localhost:4173). Use an HTTP origin when testing YouTube embeds.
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
- The homepage comparison uses the [49-task development retest](../benchmarks/matched/paired-results/README.md).
  Label the development retest and link to the full report for earlier builds. Run `node --test website/tests/*.cjs` to verify the scores against the saved runs.
  Vercel excludes the earlier leaderboard pages and their data.
- Check current GitHub release assets before linking to binaries. The install
  page uses the stable names on the latest release. Test all four downloads. Update the version and release notes link when a release ships.
- The desktop guide links to the released tag. Update it alongside the release notes.

## Desktop recordings

The [Arena recording](../examples/arena/README.md) follows two corrections with GPT and a fresh conversation with local Qwen. The landscape and portrait cuts run for 2 minutes 35 seconds. Keep the posters, MP4s, English captions, chapter times and recording notes aligned. The gateway replay reads mock provider call counts from `assets/gateway.json`. Regenerate them with `node examples/gateway/replay.js > website/assets/gateway.json`. The scoreboard replay reads the recorded test results. Regenerate them from the repository root with `node examples/arena/replay.js > website/assets/arena.json`. The [previous two-app example](../examples/two-apps/README.md) remains available.

The [team recording](../examples/team-board/README.md) runs for 2 minutes 36 seconds. It uses two checkouts and a committed test. Keep both cuts, posters, team.vtt and chapter times aligned. Each player has independent controls. Starting one closes the other.

[Parallel agents](https://youtu.be/jOm61-NxBro) uses one 107-second landscape recording at all breakpoints. The player loads YouTube only after a click. Captions and speed controls are in the YouTube player. Run `node --test website/tests/player.test.cjs` from the project root. When updating the retention experiment, copy the fixtures and results from `benchmarks/branch_retention/` to `website/assets/retention-{fixtures,results,fresh,followup,gpt,extended}.json`. The tests compare the copies to their source.

## Software factory

The hero opens `#factory`. The Festival demo has English captions, a local poster and five chapters. Verify that the initial page load makes no request to YouTube. The walkthrough uses scripted worker edits with real test execution. [Run the example](../examples/festival/README.md) with your own model.

Run `node --test website/tests/player.test.cjs` from the repository root. Test the chapter at 01:18 with captions, playback speed and a narrow viewport.

## Developers and documentation

`/developers` generates a three-worker plan in the browser. Its default tasks, commands and dependencies must match [the festival example](../examples/festival/plan.json). `/docs` is a searchable local guide. Both pages use `guides.js`, `guides.css` and the shared navigation and copy buttons. Vercel serves both HTML files through clean URLs. Preserve the anchors when linking from GitHub.

Run `node --test website/tests/*.test.cjs` from the repository root. Verify the plan with two distinct names, one model with selection off and duplicate names with selection on. Check the mobile menu, keyboard guide search, deep links and copy buttons before deploying.

## Mac installer selection

The download page checks the architecture hint when available. For Mac browsers without a usable hint, it looks for a recognized graphics renderer. A Mac can report an Intel user agent while running on Apple silicon. Never infer the chip from that string alone. The recommendation runs in the browser. No hardware details leave the page or get stored. Both links remain available and the visitor starts the download.

When hints are missing, JavaScript is off, or the visitor is using an iPad or another platform, show both options without a recommendation. Test these cases with `node --test website/tests/mac-download.test.cjs`. Both links target the version-independent aliases published by the desktop release workflow.

## Tutorials

The written source and playback timestamps are in `docs/tutorials/library.json`. Each lesson has a source MP4 in `media/tutorials/` and a WebP screenshot and WebVTT captions in `website/assets/tutorials/`. Use the same narration text in the steps and caption track. Update all three assets when the recording changes. The gallery loads only images, and lesson videos wait for playback.

Articles on /docs use the introductions and practical advice in docs/tutorials/articles.json. The six YouTube uploads map to lessons through docs/tutorials/videos.json. Times are absolute seconds from the start of the upload. The start field includes the chapter card, video marks the start of narration and end is the next chapter boundary. Change the map if a cut or upload changes. Keep every video file outside website/. The Vercel project should only serve posters, text and code.

From the repository root, regenerate the static pages and check the guide links.

```sh
python scripts/build_tutorials.py
python scripts/build_tutorials.py --check
node --test website/tests/*.test.cjs
```
