"""Turn literal input/output examples into ordinary tests for a known public API."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import json
import math
from pathlib import PurePosixPath
import re

from kaos.harness import regression


def neighbors(rows, *, percent=None):
    """Bounded adjacent probes inside the observed range of a scalar integer input."""
    if not rows or any(len(row) != 1 or type(row[0]) is not int for row in rows):
        return rows
    values = sorted({row[0] for row in rows})
    expanded = list(rows)
    if percent is not None:
        # Whole percent rates have a 100-unit cycle. Test both sides of the
        # parity distinction between half-up and ties-to-even when possible.
        parity = set()
        for value in range(values[0], min(values[-1] + 1, values[0] + 200)):
            quotient, fraction = divmod(value * percent, 100)
            if fraction == 50 and quotient % 2 not in parity:
                parity.add(quotient % 2)
                if len(expanded) < 10 and [value] not in expanded:
                    expanded.append([value])
    for offset in (1, 2):
        for value in values:
            for adjacent in (value - offset, value + offset):
                if len(expanded) >= 10:
                    return expanded
                if values[0] < adjacent < values[-1] and [adjacent] not in expanded:
                    expanded.append([adjacent])
    return expanded


@dataclass(frozen=True)
class Entry:
    module: str
    name: str
    arity: int
    parameters: tuple[str, ...] = ()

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

    def probe(self, cases):
        """Emit one JSON row per valid example in the disposable reference checkout."""
        table = json.dumps(cases)
        if self.name:
            return ("import json\nimport unittest\n"
                    f"from {self.module} import {self.name}\n"
                    "class Probe(unittest.TestCase):\n"
                    "    def test_examples(self):\n"
                    f"        for args in json.loads({table!r}):\n"
                    f"            print('KAOS_CASE=' + json.dumps({self.name}(*args), allow_nan=False))\n").encode()
        return (f"const run = require('{self.module}');\n"
                f"for (const args of {table}) console.log('KAOS_CASE=' + JSON.stringify(run(...args)));\n").encode()

    def named_inputs(self, block, label):
        """Read a stream of literals. A pretty-printed row may span multiple lines."""
        if len(block) > 6000:
            raise ValueError("Oversized example table")
        if self.name:
            # Accept Python constants between tokens without touching quoted strings.
            constants = {"None": "null", "False": "false", "True": "true"}
            block = re.sub(r'"(?:[^"\\]|\\.)*"|\b(?:None|False|True)\b',
                           lambda token: constants.get(token[0], token[0]), block)
        decoder = json.JSONDecoder(parse_constant=_invalid)
        rows = []
        block = block.strip()
        while block:
            value, end = decoder.raw_decode(block)
            if isinstance(value, dict):
                if not self.parameters or set(value) != set(self.parameters):
                    raise ValueError("Incorrect parameter names")
                value = [value[name] for name in self.parameters]
            if not isinstance(value, list) or len(value) != self.arity:
                raise ValueError("Incorrect arguments")
            rows.append(value)
            block = block[end:].lstrip()
        return self.inputs(json.dumps({"rule": label, "inputs": rows}))

    def inputs(self, block):
        if len(block) > 6000:
            raise ValueError("Oversized example table")
        try:
            data = json.loads(block)
        except ValueError:
            # A model sometimes uses unquoted JS keys or Python string literals.
            # Never evaluate an expression from a proposed example.
            quoted = re.sub(r'([{,]\s*)([a-zA-Z_]\w*)\s*:', r'\1"\2":', block)
            data = ast.literal_eval(quoted)
        if not isinstance(data, dict):
            raise ValueError("Missing example data")
        label = data.get("rule")
        cases = data.get("inputs")
        if (not isinstance(label, str) or not re.fullmatch(regression._LABEL, label)
                or not isinstance(cases, list) or not 2 <= len(cases) <= 12):
            raise ValueError("Invalid example table")
        if self.arity == 1 and any(not isinstance(args, list) or len(args) != 1 for args in cases):
            cases = [[value] for value in cases]
        if (self.arity > 1 and len(cases) % self.arity == 0
                and any(not isinstance(value, list) for value in cases)):
            # Flattened positional arguments, e.g. [items, index, items, index].
            cases = [cases[i:i + self.arity] for i in range(0, len(cases), self.arity)]
        unique = []
        for args in cases:
            if not isinstance(args, list) or len(args) != self.arity:
                raise ValueError("Incorrect argument count")
            _validate(args)
            if json.loads(json.dumps(args)) != args:
                raise ValueError("Non-JSON argument")
            if not any(json.dumps(args) == json.dumps(row) for row in unique):
                unique.append(args)
        if len(unique) < 2:
            raise ValueError("Too few distinct cases")
        return label, unique

    def capture(self, label, cases, result):
        if result.returncode:
            raise ValueError("Reference failed")
        values = [json.loads(line.split('KAOS_CASE=', 1)[1]) for line in result.output.splitlines()
                  if re.match(r"^(?:# )?KAOS_CASE=", line)]
        if len(values) != len(cases):
            raise ValueError("Incomplete reference output")
        table = [{"args": args, "expected": value} for args, value in zip(cases, values, strict=True)]
        return self.render(json.dumps({"rule": label, "cases": table}))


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
            tests = ast.parse(example)
        except (SyntaxError, RecursionError):
            return None
        if len(functions) != 1:
            return None
        fn = functions[0]
        args = fn.args
        if (fn.decorator_list or args.kwonlyargs or args.defaults or args.vararg or args.kwarg
                or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn))):
            return None
        # A qualified import can be one of many modules on the same line.
        # Require a call to this exact function through the imported name.
        calls = {node.func.value.id for node in ast.walk(tests) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and node.func.attr == fn.name
                 and isinstance(node.func.value, ast.Name)}
        modules = set()
        for node in tests.body:
            if (isinstance(node, ast.ImportFrom) and not node.level and node.module
                    and node.module.split(".")[-1] == path.stem and any(a.name == fn.name for a in node.names)):
                modules.add(node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == path.stem and (alias.asname or alias.name) in calls:
                        modules.add(alias.name)
        if len(modules) == 1:
            names = tuple(a.arg for a in args.posonlyargs + args.args)
            return Entry(modules.pop(), fn.name, len(names), names)
    if (path.suffix in (".js", ".cjs") and PurePosixPath(item.example).parent == path.parent
            and "node:test" in example and source.count("module.exports") == 1):
        match = re.search(r"module\.exports\s*=\s*(?:\(([\w, ]+)\)|(\w+))\s*=>", source)
        if not match:
            return None
        names = tuple(name.strip() for name in (match[1] or match[2]).split(","))
        if not all(n.isidentifier() for n in names):
            return None
        if re.search(r"""require\(['"]\./""" + re.escape(path.name) + r"""['"]\)""", example):
            return Entry("./" + path.name, "", len(names), names)
        if path.suffix == ".js" and re.search(
                r"""require\(['"]\./""" + re.escape(path.stem) + r"""['"]\)""", example):
            return Entry("./" + path.stem, "", len(names), names)
    return None
