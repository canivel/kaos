"""Run on individual worker copies and on the assembled artifact."""

import ast
from pathlib import Path

for filename in ["features.py", "model.py", "evaluate.py", "serve.py"]:
    path = Path(filename)
    if path.exists():
        ast.parse(path.read_text(encoding="utf-8"), filename)
