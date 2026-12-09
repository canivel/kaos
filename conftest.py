"""Root conftest — make benchmarks/ importable.

The falsifiable-eval benchmark suites live under benchmarks/ (moved from the
repo root in v2.0) but keep their historical top-level module names
(``demo_action_realization_bench`` etc.) so the sha256-locked probe adapters,
their internal imports, and the experiments-journal references stay stable.
"""

import os
import sys
from pathlib import Path

# Tests never start a language server found on the machine that runs them;
# the ones about diagnostics switch it on with their own fake server.
os.environ["KAOS_LSP"] = "0"

_BENCH = str(Path(__file__).resolve().parent / "benchmarks")
if _BENCH not in sys.path:
    sys.path.insert(0, _BENCH)


# ── Windows ──────────────────────────────────────────────────────────
# Test files that need a POSIX system to mean anything: they run bash lines,
# write `#!/bin/sh` programs and mark them executable, or exercise the macOS /
# Linux sandbox and process groups. The Windows side of the same code is
# covered by tests/test_harness_hostos.py, which checks the argument lists and
# flags KAOS would hand to Windows.
_POSIX_ONLY = {
    "test_harness_sandbox.py": "the sandbox is sandbox-exec (macOS) or bwrap (Linux); "
                               "Windows has none",
    "test_harness_background.py": "runs bash lines and checks POSIX process groups",
    "test_harness_workspace.py": "runs bash lines through the workspace shell",
    "test_harness_tools.py": "runs bash lines through the bash tool",
    "test_ccr_tools_runner.py": "runs bash lines through shell_exec",
    "test_harness_remote.py": "uses a fake `gh` written as a #!/bin/sh program",
    "test_claude_structured.py": "uses a fake `claude` written as a #!/bin/sh program",
    "test_harness_models.py": "uses fake CLIs written as #!/bin/sh programs",
}


def pytest_collection_modifyitems(config, items):
    if sys.platform != "win32":
        return
    import pytest
    for item in items:
        why = _POSIX_ONLY.get(Path(str(item.fspath)).name)
        if why:
            item.add_marker(pytest.mark.skip(reason=f"POSIX only: {why}"))


# ── the person's own settings folder is never a test's ───────────────
import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _kaos_home_is_never_the_real_one(tmp_path_factory, monkeypatch):
    """A test that does not choose a KAOS_HOME gets an empty one. Without this
    a conversation started in a test would register its temporary folder as a
    project in the real ~/.kaos."""
    if not os.environ.get("KAOS_HOME"):
        monkeypatch.setenv("KAOS_HOME", str(tmp_path_factory.mktemp("kaos-home")))
