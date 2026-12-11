# The KAOS website

Static pages: no build step, no external requests, no tracking.

| File | Page |
| --- | --- |
| `index.html` | what KAOS is and how it differs |
| `evidence.html` | every number on the site and where it came from |
| `download.html` | installers from GitHub Releases, pip, requirements |
| `styles.css`, `site.js`, `favicon.svg` | shared |
| `vercel.json` | clean URLs, security headers, short links (`/docs`, `/github`, `/releases`) |

## See it locally

```bash
python3 -m http.server 4173 --directory website
```

## Host it on Vercel

Set the project's **Root Directory** to `website`, framework preset "Other",
no build command. Or from a terminal:

```bash
cd website && vercel            # a preview
cd website && vercel --prod     # production
```

Add the domain under the project's Domains once it is bought.

## Rules for what the pages say

- A number appears only if a registered comparison produced it, with its
  limits beside it (`benchmarks/terminal_bench/dev/`). No benchmark score is
  claimed.
- Results that went against KAOS are shown like the others.
- What is not measured is listed as not measured.
- Download links use `releases/latest/download/<name>` with the version-free
  names the packaging workflow attaches (`KAOS-macos-arm64.dmg`,
  `KAOS-macos-x86_64.dmg`, `KAOS-Setup.exe`, `kaos-linux-x86_64`). They work
  once a release carrying those files exists.
- Links to documentation point at the `main` branch on GitHub.
