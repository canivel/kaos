"""Invoke the test interpreter through the workspace's selected shell."""
import os
import shlex
import sys

from kaos.harness import hostos


def python_command():
    if hostos.is_powershell():
        # Windows CI installs a copy the AppContainer can execute.
        path = os.getenv("KAOS_TEST_PYTHON") or sys.executable
        return "& '" + path.replace("'", "''") + "'"
    return shlex.quote(sys.executable)
