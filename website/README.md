# Kaos website

[www.kaosharness.com](https://www.kaosharness.com/) runs on the
`kaos-harness` Vercel project. The root domain redirects to www. This is a
static site with one server function for the [contact form](contact.html).

## Support and contact

Run `npm ci --ignore-scripts` in `website/` before the Node tests. The form sends JSON to `/api/contact`. Support goes to `support@kaosharness.com` and general questions go to `contact@kaosharness.com`. The visitor’s address is only used for Reply-To and the plain text message. The API ignores any supplied destination.

Use an SMTP-only app password for `website@kaosharness.com`. Set `KAOS_SMTP_PASSWORD` as a sensitive production variable in the kaos-harness Vercel project, then deploy. Keep credentials out of the client and repository. Without the variable the API returns 503. Use `vercel dev` to test the function locally. Check both recipient inboxes and Reply-To before making the form public. The burst limit is per warm function instance. A site-wide limit requires a shared rate limiter.

## Static pages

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
- `weave.js` draws the homepage trefoil with WebGL 2. Check drag, pause,
  reduced motion, the static fallback (`assets/weave.jpg`) and mobile scrolling.
- `site.js` handles navigation, chapter playback, the demo selector and copy buttons.
- Check the [132-project results](../docs/benchmarks-4.md) against the saved runs with `node --test website/tests/*.test.cjs`. Historical comparisons stay in the test fixtures.
- Keep public copy focused on user actions and outcomes. Leave scoring formulas, activation thresholds and internal prompts out of pages and client scripts. Vercel excludes test fixtures, raw JSON, transcript files and video files.
- Check current GitHub release assets before linking to binaries. The install
  page uses the stable names on the latest release. Test all four downloads. Update the version and release notes link when a release ships.
- The desktop guide links to the released tag. Update it alongside the release notes.

## Desktop recordings

Use the four demo links to switch between recordings. Check chapter playback, deep links and the browser back button. Changing demos should stop the previous player.

## Software factory

The hero opens `#factory`. The Festival demo has English captions, a local poster and five chapters. Verify that the initial page load makes no request to YouTube. The walkthrough uses scripted worker edits with real test execution. [Run the example](../examples/festival/README.md) with your own model.

Run `node --test website/tests/player.test.cjs` from the repository root. Test the chapter at 01:18 with captions, playback speed and a narrow viewport.

## Developers and documentation

The developer page covers CLI and MCP setup. The docs page has searchable written tutorials and quick answers. Check both searches at mobile widths. Use the website summaries in `scripts/build_tutorials.py` for steps that need different wording from the recording.

## Mac installer selection

The download page checks the architecture hint when available. For Mac browsers without a usable hint, it looks for a recognized graphics renderer. A Mac can report an Intel user agent while running on Apple silicon. Never infer the chip from that string alone. The recommendation runs in the browser. No hardware details leave the page or get stored. Both links remain available and the visitor starts the download.

When hints are missing, JavaScript is off, or the visitor is using an iPad or another platform, show both options without a recommendation. Test these cases with `node --test website/tests/mac-download.test.cjs`. Both links target the version-independent aliases published by the desktop release workflow.

## Tutorials

The written source and playback timestamps are in `docs/tutorials/library.json`. Each lesson has a source MP4 in `media/tutorials/` and a WebP screenshot and WebVTT captions in `website/assets/tutorials/`. Use the same narration text in the steps and caption track. Update all three assets when the recording changes. The gallery loads only images, and lesson videos wait for playback.

Articles on /docs use the introductions and practical advice in docs/tutorials/articles.json. The YouTube uploads map to lessons through docs/tutorials/videos.json. Times are absolute seconds from the start of the upload. The start field includes the chapter card, video marks the start of narration and end is the next chapter boundary. Change the map if a cut or upload changes. Keep every video file outside website/. The Vercel project should only serve posters, text and code.

From the repository root, regenerate the static pages and check the guide links.

```sh
python scripts/build_tutorials.py
python scripts/build_tutorials.py --check
node --test website/tests/*.test.cjs
```
