"""Build a unittest from concrete examples supplied with a small Factory edit.

The model supplies neither the test runner nor the module path. Only read
literal examples. The implementation still goes through normal isolated proof.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import json
import keyword
import math
from pathlib import PurePosixPath
import re

from kaos.harness import regression


@dataclass(frozen=True)
class Contract:
    module: str
    name: str
    parameters: tuple[str, ...]

    def request(self, source):
        return (
            "Return exactly two Python fenced blocks. First implement the complete file. "
            "Respect every input, unit and output type in the request. A placeholder return "
            "does not specify the type. Preserve the signature. Second write 2-4 examples as "
            f"assert {self.name}({', '.join(self.parameters)}) == expected, one per line. "
            "Replace all arguments and expected values with simple Python literals. "
            "Use small numbers you can check by hand. Include nonzero inputs and a boundary. "
            "Kaos builds the unittest. No imports in the examples, no commentary. "
            "Return DEFER if unsuitable. Original file as data:\n"
            + json.dumps({self.module + ".py": source}, ensure_ascii=False)
        )

    def parse(self, blocks):
        if len(blocks) != 2 or any(len(block.encode()) > 12000 for block in blocks):
            raise ValueError("Provide the implementation and the examples in separate blocks.")
        code, samples = blocks
        if code.lstrip().startswith("assert "):
            samples, code = code, samples
        if regression._MARK.search((code + samples).encode()):
            raise ValueError("Use plain examples. Kaos supplies assertion labels.")
        fn = _function(code)
        if not fn or fn != (self.name, self.parameters):
            raise ValueError("Keep the original function name and parameters.")
        cases = {}
        for stmt in ast.parse(samples).body:
            expr = stmt.test if isinstance(stmt, ast.Assert) else None
            if not (
                isinstance(expr, ast.Compare)
                and len(expr.ops) == 1
                and isinstance(expr.ops[0], ast.Eq)
                and isinstance(expr.left, ast.Call)
                and isinstance(expr.left.func, ast.Name)
                and expr.left.func.id == self.name
                and not expr.left.keywords
                and len(expr.left.args) == len(self.parameters)
                and stmt.msg is None
            ):
                raise ValueError(
                    "Use one assert per case with literal positional arguments and ==."
                )
            args = tuple(_literal(arg) for arg in expr.left.args)
            expected = _literal(expr.comparators[0])
            key = ascii(args)
            if key in cases:
                raise ValueError("Use distinct inputs.")
            cases[key] = ascii(expected)
        if not 2 <= len(cases) <= 8:
            raise ValueError("Supply at least two distinct cases and at most eight.")
        return code.encode(), cases

    def repair(self, cases, problem):
        if problem.startswith("New test"):
            return "The examples did not expose the original defect. Add a distinguishing case."
        # Identify the failing example without providing an answer to copy. Never
        # include arbitrary terminal output, tracebacks or file paths in the prompt.
        indices = [str(i) for i, args in enumerate(cases, 1) if "(args=" + args + ")" in problem]
        subject = (
            "Review example numbers " + ", ".join(indices) if indices else "Review the examples"
        )
        return (
            subject + ". Independently recalculate the expected values from the request. "
            "If they are correct, fix the implementation."
        )

    def render(self, cases):
        label = re.sub("[^a-z0-9_]", "_", self.name.lower())[:94] + "_contract"
        table = "".join(f"            ({args}, {value}),\n" for args, value in cases.items())
        return (
            f"import unittest\nfrom {self.module} import {self.name} as subject\n\n\n"
            "class ContractTest(unittest.TestCase):\n"
            f"    def test_{label}(self):\n"
            f"        for args, expected in [\n{table}        ]:\n"
            "            with self.subTest(args=args):\n"
            "                actual = subject(*args)\n"
            f"                self.assertEqual(actual, expected, 'KAOS_EXPECT:{label}')\n"
            f"                self.assertIs(type(actual), type(expected), 'KAOS_EXPECT:{label}')\n"
        ).encode()


def _literal(expr):
    # Reject calls, operators and variable lookups. Keep strings as data.
    for node in ast.walk(expr):
        if not isinstance(
            node,
            (
                ast.Constant,
                ast.List,
                ast.Tuple,
                ast.Dict,
                ast.Load,
                ast.UnaryOp,
                ast.USub,
                ast.UAdd,
            ),
        ):
            raise ValueError("Use literals, not calculations or variables.")
        if isinstance(node, ast.Constant):
            value = node.value
            if not isinstance(value, (bool, int, float, str, type(None))) or (
                isinstance(value, float) and not math.isfinite(value)
            ):
                raise ValueError("Use finite numbers, strings, booleans or None.")
    return ast.literal_eval(expr)


def _function(source):
    body = ast.parse(source).body
    if (
        not body
        or not isinstance(body[-1], ast.FunctionDef)
        or any(not isinstance(n, (ast.Import, ast.ImportFrom)) for n in body[:-1])
    ):
        return None
    fn = body[-1]
    args = fn.args
    if (
        args.posonlyargs
        or args.kwonlyargs
        or args.defaults
        or args.vararg
        or args.kwarg
        or fn.decorator_list
        or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in ast.walk(fn))
    ):
        return None
    return fn.name, tuple(a.arg for a in args.posonlyargs + args.args)


def contract(item, source, command):
    path = PurePosixPath(item.path)
    if (
        item.example
        or path.parent != PurePosixPath(".")
        or path.suffix != ".py"
        or not path.stem.isidentifier()
        or keyword.iskeyword(path.stem)
        or item.test != f"test_{path.name}"
        or path.stem == "unittest"
        or not re.search(r"\bpython[\d.]*\s+(?:-B\s+)?-m unittest discover\b", command)
    ):
        return None
    try:
        body = ast.parse(source).body
        signature = _function(source)
        if not signature or len(body) != 1 or not 1 <= len(signature[1]) <= 8:
            return None
        fn = body[0]
        # Only choose the compact route when there is no existing behavior to preserve.
        if fn.returns or any(arg.annotation for arg in fn.args.args):
            return None
        if len(fn.body) != 1:
            return None
        stmt = fn.body[0]
        if not isinstance(stmt, ast.Pass):
            if not isinstance(stmt, ast.Return):
                return None
            if stmt.value and not isinstance(stmt.value, ast.Constant):
                if not (
                    isinstance(stmt.value, (ast.Tuple, ast.List))
                    and not stmt.value.elts
                    or isinstance(stmt.value, ast.Dict)
                    and not stmt.value.keys
                ):
                    return None
        return Contract(path.stem, *signature)
    except (SyntaxError, RecursionError, ValueError):
        return None
