"""Turn literal input/output examples into ordinary tests for a known public API."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import json
import math
from pathlib import PurePosixPath
import re

from kaos.harness import regression


@dataclass(frozen=True)
class Entry:
    module: str
    name: str
    arity: int

    def render(self, text):
        data = json.loads(text, parse_constant=_invalid)
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        label = data.get("rule")
        cases = data.get("cases")
        if (not isinstance(label, str) or not re.fullmatch(regression._LABEL, label)
                or not isinstance(cases, list) or not 2 <= len(cases) <= 10):
            raise ValueError("Provide one snake_case rule and 2-10 cases")
        unique = set()
        rows = []
        for case in cases:
            if (not isinstance(case, dict) or set(case) != {"args", "expected"}
                    or not isinstance(case["args"], list) or len(case["args"]) != self.arity):
                raise ValueError(f"Each case needs {self.arity} positional arguments and expected")
            _validate(case)
            key = json.dumps(case["args"], sort_keys=True)
            if key in unique:
                raise ValueError("Repeated input")
            unique.add(key)
            rows.append([case["args"], case["expected"]])
        if self.name:
            table = "".join(f"            {ascii(row)},\n" for row in rows)
            return (f"import unittest\nfrom {self.module} import {self.name}\n\n\n"
                    "class RegressionTest(unittest.TestCase):\n"
                    f"    def test_{label}(self):\n"
                    f"        for args, expected in [\n{table}        ]:\n"
                    "            with self.subTest(args=args):\n"
                    f"                actual = {self.name}(*args)\n"
                    f"                self.assertEqual(actual, expected, 'KAOS_EXPECT:{label}')\n").encode()
        table = "".join(f"    {json.dumps(row)},\n" for row in rows)
        return ("const test = require('node:test');\n"
                "const assert = require('node:assert/strict');\n"
                f"const run = require('{self.module}');\n\n"
                f"test('{label}', () => {{\n"
                f"  for (const [args, expected] of [\n{table}  ]) {{\n"
                f"    assert.deepStrictEqual(run(...args), expected, 'KAOS_EXPECT:{label}');\n"
                "  }\n});\n").encode()


def _invalid(value):
    raise ValueError("Invalid JSON literal")


def _validate(value):
    if isinstance(value, dict):
        if "__proto__" in value:
            raise ValueError("Not a portable object key")
        for child in value.values():
            _validate(child)
    elif isinstance(value, list):
        for child in value:
            _validate(child)
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Non-finite number")


def entry(item, source, example):
    """Use the same callable as the existing test. Defer on ambiguous imports."""
    path = PurePosixPath(item.path)
    if path.suffix == ".py" and path.stem.isidentifier():
        try:
            functions = [node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)
                         and not node.name.startswith("_")]
            imports = [node for node in ast.parse(example).body if isinstance(node, ast.ImportFrom)
                       and not node.level and node.module and node.module.split(".")[-1] == path.stem]
        except (SyntaxError, RecursionError):
            return None
        if len(functions) == len(imports) == 1:
            fn, imp = functions[0], imports[0]
            args = fn.args
            if (not fn.decorator_list and not args.kwonlyargs and not args.defaults and not args.vararg
                    and not args.kwarg and not any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn))
                    and any(a.name == fn.name for a in imp.names)):
                return Entry(imp.module, fn.name, len(args.posonlyargs + args.args))
    if (path.suffix in (".js", ".cjs") and PurePosixPath(item.example).parent == path.parent
            and "node:test" in example and source.count("module.exports") == 1):
        match = re.search(r"module\.exports\s*=\s*\(([\w, ]+)\)\s*=>", source)
        if match and re.search(r"""require\(['"]\./""" + re.escape(path.name) + r"""['"]\)""", example):
            return Entry("./" + path.name, "", len(match[1].split(",")))
        if match and path.suffix == ".js" and re.search(
                r"""require\(['"]\./""" + re.escape(path.stem) + r"""['"]\)""", example):
            return Entry("./" + path.stem, "", len(match[1].split(",")))
    return None
