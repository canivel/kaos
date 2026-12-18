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

GitHub Actions builds the four installers. The build workflow has read-only access. The [Mac release workflow](../.github/workflows/mac-release.yml) controls signing and publication. Each release starts from a tested commit on protected `main`.

- Windows needs Inno Setup (`iscc`) on PATH; without it the folder `dist/KAOS/`
  is built and no installer is made.
- Linux is one file. Its desktop app opens in the browser (no native window).

## Signing

### Mac distribution

**Rehearse without publishing.** Run `gh workflow run package.yml --ref main` and follow the **package** and **Sign Mac installers** workflows. A manual build on main signs both architectures and saves the verified images as Actions artifacts. It never changes the public downloads. Other branches receive unsigned staging artifacts for testing only.

**Prepare a desktop release.** Push `desktop-vX.Y.Z` at the current main commit. The version must match `pyproject.toml`. Wait for both workflows. The signing workflow requires a successful main CI run and a successful package run from this repository. It verifies the tag again before attaching anything. Keep main at that commit until attachment completes.

- The signing jobs run on fresh GitHub-hosted Macs, one per architecture. They import the Developer ID identity into a temporary keychain, sign the nested components and app, submit to Apple, staple the ticket, sign and notarize the DMG, then verify a fresh copy. Both must pass before any installer attaches.
- The attachment job gets release write permission and no Apple credentials. It creates or fills a draft, copies the installers to their stable download aliases and verifies the SHA-256 digests. The desktop draft stays private for the separate updater and final release review. Do not attach the raw Mac artifacts from **package**.
- The older `vX.Y.Z` tag flow publishes its GitHub release after installer verification. A release published through GitHub also triggers packaging. The workflow leaves completed downloads in place. Never use a branch that looks like a release tag.
- To retry, rerun failed jobs on the original workflow. Review any conflicting assets in a partially uploaded draft before retrying. A failed Apple submission, incorrect architecture or missing signing secret blocks the release. Never work around it by uploading an unsigned image.

**Credential rotation.** Keep the `mac-signing` environment limited to the `main` branch with no tag rules. Store the Developer ID Application identity as a password-protected PKCS#12 archive in `KAOS_P12_BASE64` and the password in `KAOS_P12_PASSWORD`. Use a dedicated App Store Connect team API key with the Developer role. Set `KAOS_NOTARY_KEY_BASE64`, `KAOS_NOTARY_KEY_ID` and `KAOS_NOTARY_ISSUER`. Use the base64-encoded archive and API key file contents, with no line breaks. Replace expiring identities before the next release and rehearse on main. The account Admin key and desktop updater seed stay off GitHub.

### Local verification and recovery

If `hdiutil create` reports `Resource busy`, the packager retries after two seconds and then six seconds. Each attempt creates a temporary image in its own directory. The packager verifies the image before replacing the destination. Other disk errors and failed verification stop the build immediately. This retry applies only to image creation. The signing, notarization and release checks still run separately.

Use Xcode and a valid Developer ID Application identity and notarytool profile. Set `KAOS_SIGN_IDENTITY` and `KAOS_NOTARY_PROFILE` together to sign a local build.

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

1. Confirm the desktop draft contains the four verified installers and their aliases. Check the tag, commit and signing workflow. Use the exact tagged checkout for the updater.
2. On the signing machine, verify the checkout and run `uv run --frozen --extra ui python packaging/update_package.py` at the repository root. The tool reads the owner-only seed from the local release directory and refuses a dirty checkout or mismatched key. The public key is pinned in [the bootstrap](../kaos/_updates.py).
3. Attach the generated `dist/Kaos-<version>-<runtime>.kupdate` to the same draft as the installers. Use the exact filename. Recompute SHA256SUMS to include the updater, replace the draft manifest and compare the uploaded digests with the originals. Publish the stable `desktop-v<version>` tag as the latest GitHub release.
4. Check the public download, signature and version. Use a disposable home with the previous installer to test the upgrade. Confirm that a modified payload is rejected and an interrupted first launch keeps the previous version.

Each package contains the application Python modules and UI files, with the signature covering the entire archive. It is independent of the previous app version. The bootstrap, interpreter and native libraries come from the full installer. The runtime ID covers the dependency lock, launcher, signing key, package initializer, voice build recipe and PyInstaller specification. For an incompatible change outside those files, change the runtime ID recipe or bootstrap and ship new installers. Keep schema changes backward compatible across application updates. Require an installer and an explicit migration plan if rollback would otherwise break.

Test the actual signed package on the oldest supported installer in a disposable home before uploading it. Start the app twice and verify that the pending package becomes active. Exercise new imports and any changed native features. Matching runtime IDs alone do not guarantee that the previous installer bundled every module. Kaos 4.0.0 requires a full installer because the 3.14.7 runtime lacks `cryptography.hazmat.primitives.ciphers.aead`. Do not publish an update targeting `b88b717813f9c2e81e2b` that depends on this module. Assign a new runtime ID before resuming those application updates.

A missing or incompatible update asset sends users to the installer. Never reissue a version with different contents. To retract a faulty update, issue a higher version containing the correction. Key rotation requires a full installer. The application signature is separate from Apple notarization and Windows Authenticode.

For a matching PyPI release, run `gh workflow run release.yml --ref desktop-v3.7.0` after publishing the desktop release. Substitute the actual tag. The manual path tests that tag, checks for a public stable release and publishes the Python distributions with the existing trusted publisher. It keeps the desktop release as the latest GitHub release so installed apps can find the signed update.
