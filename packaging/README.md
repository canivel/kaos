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
attaches Windows and Linux packages to the GitHub Release when a tag is supplied. Mac images stay in Actions as staging artifacts.

- Windows needs Inno Setup (`iscc`) on PATH; without it the folder `dist/KAOS/`
  is built and no installer is made.
- Linux is one file. Its desktop app opens in the browser (no native window).

## Signing

### Mac distribution

GitHub Actions produces ad hoc Mac artifacts for testing. Never attach those disk images directly to a release. The release Mac needs Xcode, a valid Developer ID Application identity and an Apple notarytool Keychain profile. Set `KAOS_SIGN_IDENTITY` and `KAOS_NOTARY_PROFILE` there. The local build uses both variables together. Do not put the private key or credentials in the repository.

For prebuilt artifacts, verify the workflow commit and download only the two matching Mac artifacts. Run the following on the signing Mac from a trusted checkout. Use a new output directory for each release.

```sh
version=$(python3 -c 'import tomllib;print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')
for arch in arm64 x86_64; do
  python3 packaging/macos_release.py "staging/KAOS-$version-macos-$arch.dmg" \
    --arch "$arch" --version "$version" --sign-to "verified/$version" || exit 1
done
```

The tool signs nested code before the app with a secure timestamp and hardened runtime. It requires Apple acceptance and a stapled ticket for the app and the signed disk image. It copies the app back out of the image, checks the app ID, version and architecture of every native component, and runs Gatekeeper and `syspolicy_check distribution`. To check an existing download without a signing identity, omit `--sign-to` and pass the final disk image.

Publish only after both architectures pass. Copy the two verified images to the unversioned download aliases, regenerate `SHA256SUMS` from the final files, then verify the public downloads against those checksums. A startup smoke test alone cannot establish that a browser download will pass Gatekeeper. The desktop updater uses a separate signature.

### Windows distribution

Sign `dist/KAOS/*.exe` and the Setup with `signtool` before publishing if an Authenticode certificate is available. This step is manual. Current Windows downloads are unsigned.

## Offline dictation

Before building, run `python packaging/prepare_voice.py` with Git, CMake and a C++ compiler available. The release workflow does this on each platform. The script builds a pinned revision of whisper.cpp and stages the CPU executable and MIT license in `build/voice`. PyInstaller collects them with the app. The local model is a separate, opt-in download on first use. A development build without that preparation can use a separately installed whisper-cli.

## Signing a desktop update

The standard platform builds produce full installers. The release owner adds a separate signed application package before publishing the draft. The private Ed25519 seed stays on the signing machine outside the repository. Keep an encrypted offline backup. Never put the private key in a build, artifact or project environment.

1. Freeze the tested commit. Build the four installers using the package workflow. Confirm each smoke test passed and verify the commit used by the workflow.
2. On the signing machine, verify the checkout and run `uv run --frozen --extra ui python packaging/update_package.py` at the repository root. The tool reads the owner-only seed from the local release directory and refuses a dirty checkout or mismatched key. The public key is pinned in [the bootstrap](../kaos/_updates.py).
3. Attach the generated `dist/Kaos-<version>-<runtime>.kupdate` to the same draft as the installers. Use the exact filename. Include it in SHA256SUMS and compare the uploaded digests with the originals. Publish the stable `desktop-v<version>` tag as the latest GitHub release.
4. Check the public download, signature and version. Use a disposable home with the previous installer to test the upgrade. Confirm that a modified payload is rejected and an interrupted first launch keeps the previous version.

Each package contains the application Python modules and UI files, with the signature covering the entire archive. It is independent of the previous app version. The bootstrap, interpreter and native libraries come from the full installer. The runtime ID covers the dependency lock, launcher, signing key, package initializer, voice build recipe and PyInstaller specification. For an incompatible change outside those files, change the runtime ID recipe or bootstrap and ship new installers. Keep schema changes backward compatible across application updates. Require an installer and an explicit migration plan if rollback would otherwise break.

A missing or incompatible update asset sends users to the installer. Never reissue a version with different contents. To retract a faulty update, issue a higher version containing the correction. Key rotation requires a full installer. The application signature is separate from Apple notarization and Windows Authenticode.

For a matching PyPI release, run `gh workflow run release.yml --ref desktop-v3.7.0` after publishing the desktop release. Substitute the actual tag. The manual path tests that tag, checks for a public stable release and publishes the Python distributions with the existing trusted publisher. It keeps the desktop release as the latest GitHub release so installed apps can find the signed update.
