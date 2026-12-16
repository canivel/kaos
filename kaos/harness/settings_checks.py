"""Data-only assertions for explicitly named flags and numeric settings."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import PurePosixPath
import re
import tomllib

import yaml

SUFFIXES = (".json", ".toml", ".yml", ".yaml")
_KEY = re.compile(r"[a-zA-Z_][a-zA-Z0-9_-]{0,63}")
_REQUIRE = re.compile(r"\b(?:must|always|never|required)\b", re.I)


def _scalar(value):
    return (type(value) is bool or (type(value) is int and abs(value) < 2**53)
            or (type(value) is float and math.isfinite(value)))


def _parse(path, text):
    try:
        if path.endswith(".json"):
            return json.loads(text)
        if path.endswith(".toml"):
            return tomllib.loads(text)
        return yaml.safe_load(text)
    except (yaml.YAMLError, OverflowError, RecursionError) as exc:
        raise ValueError("cannot read settings") from exc


@dataclass(frozen=True)
class Setting:
    kind: str
    path: str
    key: str
    expected: int | bool | float

    def __post_init__(self):
        if (self.kind != "setting" or not self.path.endswith(SUFFIXES)
                or PurePosixPath(self.path).is_absolute() or ".." in PurePosixPath(self.path).parts
                or not _scalar(self.expected) or not 1 <= len(self.key.split(".")) <= 8
                or not all(_KEY.fullmatch(k) for k in self.key.split("."))):
            raise ValueError("invalid setting check")

    @property
    def title(self):
        return f"{self.key} must equal {json.dumps(self.expected)}"

    def applies(self, path):
        return self.path == path

    def violations(self, data):
        for part in self.key.split("."):
            if not isinstance(data, dict) or part not in data:
                return [1]
            data = data[part]
        return [] if type(data) is type(self.expected) and data == self.expected else [1]


def mentions(text):
    """Only keys in a sentence with an explicit requirement can become checks."""
    words = set()
    for part in re.split(r"[.!?](?:\s|$)|\n", re.sub(r"```.*?(?:```|$)", "", text, flags=re.S)):
        if _REQUIRE.search(part):
            words.update(w.casefold() for w in re.findall(r"[\w-]+", part))
    return words


_VALUE = re.compile(
    r"(?<![\w-])([a-z][\w-]{0,63})[`'\"]?(?:\s+(?:flag|setting|value))?\s+"
    r"must\s+(?:now\s+)?(?:be|equal)\s+[`'\"]?"
    r"(true|false|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?)"
    r"(?![\w%]|\.[0-9])", re.I)


def explicit_values(text):
    """An edit contradicting a stated scalar is not evidence for a new check."""
    values = {}
    for key, token in _VALUE.findall(re.sub(r"```.*?```", "", text, flags=re.S)):
        try:
            value = json.loads(token.lower())
        except ValueError:
            continue
        if _scalar(value):
            values.setdefault(key.casefold(), set()).add((type(value), value))
    return values


def learn(path, before, after, words, values=None):
    """Walk mappings only. Bound work on deep documents and recursive YAML aliases."""
    old, new = _parse(path, before), _parse(path, after)
    remaining = 4096
    found = []

    def visit(left, right, prefix):
        nonlocal remaining
        if len(prefix) >= 8 or not isinstance(left, dict) or not isinstance(right, dict):
            return
        for key, value in right.items():
            remaining -= 1
            if remaining < 0 or len(found) == 8:
                return
            if not isinstance(key, str) or not _KEY.fullmatch(key) or key not in left:
                continue
            keys = (*prefix, key)
            if isinstance(value, dict):
                visit(left[key], value, keys)
            elif key.casefold() in words and _scalar(value) and _scalar(left[key]):
                explicit = (values or {}).get(key.casefold())
                if explicit and explicit != {(type(value), value)}:
                    continue
                rule = Setting("setting", path, ".".join(keys), value)
                if rule.violations(old) and not rule.violations(new):
                    found.append(rule)

    visit(old, new, ())
    return found


def parse(path, source):
    return _parse(path, source) if source is not None else None
