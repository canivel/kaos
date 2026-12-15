"""Lex qualified method names on changed source lines, without executing project code."""

from __future__ import annotations

from functools import lru_cache
import re

SUFFIXES = frozenset(
    ".ts .js .cjs .tsx .jsx .mjs .kt .java .swift .go .rb .rs .cs .dart .cpp".split()
)
_NAME = r"[A-Za-z_]\w{0,31}(?:\.[A-Za-z_]\w{0,31}){1,3}"
_TARGET = re.compile(_NAME + r"\(")
_PART = r"[A-Za-z_]\w{0,31}"
_SITE = re.compile(r"(?<![\w.$])(" + _PART + r"(?:\s*\.\s*" + _PART + r"){1,3})[ \t]*\(")


def valid(target):
    return bool(_TARGET.fullmatch(target))


@lru_cache(maxsize=1)
def _lexers():
    # Use packaged classes only. No lexer discovery or project plugins.
    from pygments.lexers.c_cpp import CppLexer
    from pygments.lexers.dotnet import CSharpLexer
    from pygments.lexers.go import GoLexer
    from pygments.lexers.javascript import DartLexer, JavascriptLexer, TypeScriptLexer
    from pygments.lexers.jsx import JsxLexer, TsxLexer
    from pygments.lexers.jvm import JavaLexer, KotlinLexer
    from pygments.lexers.objective import SwiftLexer
    from pygments.lexers.ruby import RubyLexer
    from pygments.lexers.rust import RustLexer

    return {
        ".js": JavascriptLexer,
        ".mjs": JavascriptLexer,
        ".cjs": JavascriptLexer,
        ".ts": TypeScriptLexer,
        ".tsx": TsxLexer,
        ".jsx": JsxLexer,
        ".kt": KotlinLexer,
        ".java": JavaLexer,
        ".swift": SwiftLexer,
        ".go": GoLexer,
        ".rb": RubyLexer,
        ".rs": RustLexer,
        ".cs": CSharpLexer,
        ".dart": DartLexer,
        ".cpp": CppLexer,
    }


def sites(text, suffix):
    """Index once per changed file. Do not retain source in a process cache."""
    from pygments.token import Comment, Error, String

    lexer = _lexers()[suffix](stripnl=False, ensurenl=True)
    clean = []
    for kind, value in lexer.get_tokens(text):
        if kind in Comment or kind in String or kind in Error:
            value = re.sub(r"[^\n]", "\x00", value)
        clean.append(value)
    found = {}
    source = "".join(clean)
    previous, lineno = 0, 1
    for match in _SITE.finditer(source):
        start = match.start()
        lineno += source.count("\n", previous, start)
        previous = start
        # Exclude a suffix of a longer chain, including "other. client.save(".
        pos = start - 1
        while pos >= 0 and source[pos].isspace():
            pos -= 1
        if pos >= 0 and source[pos] == ".":
            continue
        name = "".join(match.group(1).split()) + "("
        found.setdefault(name, set()).add(lineno)
    return {name: sorted(lines) for name, lines in found.items()}
