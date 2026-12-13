# KAOS website

[www.kaosharness.com](https://www.kaosharness.com/) runs on the
`kaos-harness` Vercel project. The root domain redirects to www. The site serves static pages and one Vercel function for support requests.
Fonts and posters are local. No video player contacts YouTube on page load.

Run locally from the repository root with
`npx serve website -l 4173`. Open
[localhost:4173](http://localhost:4173). Use a server that supports HTTP byte ranges to test chapter seeking.
Vercel serves the same pages with clean URLs and handles the short links
`/docs`, `/github` and `/releases`.

From the linked `website/` folder, use `npx vercel` for a preview or
`npx vercel --prod` to publish. Keep the framework preset on Other.

## Contact form

Run `npm ci` and `npm test` in `website/` with Node 22 or newer. The tests use a simulated mail transport. The static server above can show the form. Use Vercel to test the function.

The form posts the reply address and message to `/api/contact`. The function sends plain text from `website@kaosharness.com` to `support@kaosharness.com` over [Purelymail SMTP](https://support.purelymail.com/a/solutions/articles/159000430778). Only the reply address comes from the visitor. Store the sender’s app password as the sensitive Vercel variable `KAOS_SMTP_PASSWORD`. Keep credentials out of the repository and browser. Redeploy after changing the variable.

Without the variable, the function returns 503. A success response means SMTP accepted the message. Verify receipt in the support inbox before launch. The form checks the request origin and message size, includes a hidden spam field and limits each client to three requests per minute per warm instance. Separate instances have independent counters.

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
- The timing chart in `index.html` uses the [verified trial data](../benchmarks/terminal_bench/dev/speed-2026-12-12.results.json).
  Each `data-seconds` list gives total, logs, async and Vim times in that order.
  Keep the static totals, bar widths, captions, evidence tables and root README
  consistent. Test every task button with reduced motion enabled.
- Keep the limits of each comparison alongside its results. Use registered
  runs in `benchmarks/terminal_bench/dev/`. Include negative results and
  distinguish unknowns from measured outcomes. No benchmark score is claimed.
- Check current GitHub release assets before linking to binaries. The install
  page uses the stable names on the latest release. Test all four downloads. Update the version and release notes link when a release ships.
- The desktop guide links to the released tag. Update it alongside the release notes.

## Desktop recordings

Set the two video IDs in `youtubeIds` in `site.js`. An empty ID selects the local player. When an ID is present, a click on a poster, Watch link or chapter opens a [privacy-enhanced YouTube embed](https://support.google.com/youtube/answer/171780) for that recording. The local player keeps the portrait cut, English captions and extra controls available if YouTube is blocked. Both routes keep the original downloads. Verify both chapter lists and playback on mobile when a recording changes.

The [Arena recording](../examples/arena/README.md) follows two corrections with GPT and a fresh conversation with local Qwen. The landscape and portrait cuts run for 2 minutes 35 seconds. Keep the posters, MP4s, English captions, chapter times and recording notes aligned. The gateway replay reads mock provider call counts from `assets/gateway.json`. Regenerate them with `node examples/gateway/replay.js > website/assets/gateway.json`. The scoreboard replay reads the recorded test results. Regenerate them from the repository root with `node examples/arena/replay.js > website/assets/arena.json`. The [previous two-app example](../examples/two-apps/README.md) remains available.

The [team recording](../examples/team-board/README.md) runs for 2 minutes 36 seconds. It uses two checkouts and a committed test. Keep both cuts, posters, team.vtt and chapter times aligned. Each player has independent controls. Starting one pauses the other.
