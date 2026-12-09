#!/bin/sh
# KAOS installer. Installs the `kaos` command for the current user only:
# nothing is written outside your home folder and nothing needs sudo.
#
#   curl -fsSL https://raw.githubusercontent.com/canivel/kaos/main/scripts/install.sh | sh
#
# Options (environment variables):
#   KAOS_EXTRAS   what to include (default: desktop,mcp — the app, the terminal
#                 client and connectors). Use "all" for everything.
#   KAOS_VERSION  a specific version, e.g. 2.1.0 (default: the latest)
set -eu

EXTRAS="${KAOS_EXTRAS:-desktop,mcp}"
SPEC="kaos-harness[${EXTRAS}]"
[ -n "${KAOS_VERSION:-}" ] && SPEC="${SPEC}==${KAOS_VERSION}"

say() { printf '%s\n' "$*"; }
fail() { say "kaos install: $*" >&2; exit 1; }

if command -v uv >/dev/null 2>&1; then
    say "Installing ${SPEC} with uv…"
    uv tool install --upgrade "${SPEC}"
elif command -v pipx >/dev/null 2>&1; then
    say "Installing ${SPEC} with pipx…"
    pipx install --force "${SPEC}"
elif command -v python3 >/dev/null 2>&1; then
    python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
        || fail "Python 3.11 or newer is needed (found $(python3 -V 2>&1)). Install uv instead: https://docs.astral.sh/uv/"
    say "Installing ${SPEC} with pip (for your user only)…"
    python3 -m pip install --user --upgrade "${SPEC}" \
        || fail "pip could not install it. The easiest fix is to install uv (https://docs.astral.sh/uv/) and run this again."
else
    fail "Neither uv, pipx nor python3 was found. Install uv first: https://docs.astral.sh/uv/"
fi

if ! command -v kaos >/dev/null 2>&1; then
    say ""
    say "Installed, but 'kaos' is not on your PATH yet. Open a new terminal, or add"
    say "~/.local/bin to PATH (with uv: run 'uv tool update-shell')."
    exit 0
fi

say ""
say "KAOS $(kaos --version 2>/dev/null | head -1) is installed. Next:"
say "  kaos up      see which agents and models this machine has"
say "  kaos chat    start working in the current folder"
say "  kaos app     open the desktop app"
