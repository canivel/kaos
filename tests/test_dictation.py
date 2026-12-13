"""Exercise the desktop microphone handlers with Node's browser API stubs."""
from pathlib import Path
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js unavailable")
def test_dictated_product_name():
    subprocess.run(["node", str(Path(__file__).with_name("dictation.cjs"))], check=True, timeout=10)
