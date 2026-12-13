# Installers

One program per operating system, with Python and every Python dependency
inside. Nothing else has to be installed to start KAOS.

| System | File | What the person does |
| --- | --- | --- |
| macOS | `KAOS-<version>-macos-arm64.dmg` (and `-x86_64`) | open it, drag KAOS to Applications, open KAOS |
| Windows | `KAOS-Setup-<version>.exe` | run it; it installs for the current user, adds `kaos` to PATH, and offers the first-time check |
| Linux | `kaos-<version>-linux-x86_64` | `chmod +x` it and run `./kaos-… doctor fix`, then `./kaos-… app` |

## First run

The package cannot contain the things that belong to the person: Git, and a
signed-in agent to think with (Claude Code, Codex or Gemini CLI). So:

- the app's home screen shows a "Before you start" card while Git or an agent
  is missing, with an Install button per item;
- `kaos doctor fix` does the same in a terminal, asking before each install
  (`--yes` to skip the questions, `--check` to only look).

Installs use the system's own package manager (`brew`, `winget`, `npm`). A
command that needs an administrator password is shown, never run. Signing in
to an agent is always the person's own step.

On macOS and Linux `kaos doctor fix` (run from the packaged program) also links the
`kaos` command into `~/.local/bin`.

## Building

```bash
uv run --extra desktop --extra mcp --with pyinstaller python packaging/build.py   # macOS, Windows
uv run --extra ui --extra mcp --with pyinstaller python packaging/build.py        # Linux
```

Each system builds only its own installer. `.github/workflows/package.yml`
builds all of them on a version tag, or by hand from the Actions tab, and
attaches them to the GitHub Release.

- Windows needs Inno Setup (`iscc`) on PATH; without it the folder `dist/KAOS/`
  is built and no installer is made.
- Linux is one file. Its desktop app opens in the browser (no native window).

## Signing

Without signing, macOS says the app is from an unidentified developer (the
person opens it once with right-click → Open) and Windows SmartScreen warns.

- macOS: set `KAOS_SIGN_IDENTITY` to a "Developer ID Application: …" identity
  and, to notarize, `KAOS_NOTARY_PROFILE` to a `notarytool` keychain profile.
  Without them the app gets an ad-hoc signature, which Apple silicon requires
  to start it at all.
- Windows: sign `dist/KAOS/*.exe` and the Setup with `signtool` before
  publishing. Not automated here.

## What is verified

- macOS arm64: built locally; the app copied out of the .dmg runs the command
  line (`--version`, `init`, `doctor`, `doctor fix --check`, `models`, `-m`
  re-entry) and opens the desktop app from a bare environment.
- Linux arm64: built in a container (see the changelog entry for the check).
- Windows and macOS Intel: built only by the workflow, which has not run yet.

## Offline dictation

Before building, run `python packaging/prepare_voice.py` with Git, CMake and a C++ compiler available. The release workflow does this on each platform. The script builds a pinned revision of whisper.cpp and stages the CPU executable and MIT license in `build/voice`. PyInstaller collects them with the app. The local model is a separate, opt-in download on first use. A development build without that preparation can use a separately installed whisper-cli.
