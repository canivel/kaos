# KAOS website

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
- `weave.js` draws the homepage trefoil with WebGL 2. Check drag, pause,
  reduced motion, the static fallback (`assets/weave.jpg`) and mobile scrolling.
- `site.js` handles navigation, the recording chapters, the interactive customer directory and
  copying install commands.
- Keep the limits of each comparison alongside its results. Use registered
  runs in `benchmarks/terminal_bench/dev/`. Include negative results and
  distinguish unknowns from measured outcomes. No benchmark score is claimed.
- Check current GitHub release assets before linking to binaries. The install
  page uses the stable names on the latest release. Test all four downloads. Update the version and release notes link when a release ships.
- The desktop guide links to the released tag. Update it alongside the release notes.

## Desktop recording

The 52-second JavaScript recording uses the digest project and the 3.2 development client with GPT-6.1 Terra. The digest.mp4 recording, digest.vtt captions, preview.mp4 and chapter offsets belong together. The Python customer directory recording remains at assets/session.mp4. The interactive customer directory is a separate illustration.
