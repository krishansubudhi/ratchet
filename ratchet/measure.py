# Copyright 2026 Krishan Subudhi
# SPDX-License-Identifier: Apache-2.0
"""Finding files, counting lines, and spotting seams. No policy lives here."""

from __future__ import annotations

import math
import os
import re
import subprocess
from functools import lru_cache
from typing import Iterable, Mapping

CODE_EXTS = {
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".kts",
    ".scala",
    ".rb",
    ".php",
    ".cs",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".cxx",
    ".hpp",
    ".hh",
    ".m",
    ".mm",
    ".swift",
    ".dart",
    ".lua",
    ".ex",
    ".exs",
    ".erl",
    ".clj",
    ".hs",
    ".ml",
    ".r",
    ".jl",
    ".sh",
    ".bash",
    ".zsh",
    ".ps1",
    ".sql",
    ".vue",
    ".svelte",
    ".zig",
    ".nim",
}

TEST_GLOBS = [
    "**/test_*",
    "**/*_test.*",
    "**/*_tests.*",
    "**/*.test.*",
    "**/*.spec.*",
    "**/tests/**",
    "**/test/**",
    "**/testing/**",
    "**/__tests__/**",
    "**/spec/**",
]

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "venv",
    ".venv",
    "env",
    "__pycache__",
    "dist",
    "build",
    "target",
    "vendor",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
}


@lru_cache(maxsize=512)
def _regex(glob: str) -> re.Pattern[str]:
    """A gitignore-style glob: `**/` is any directories, `*` stays in a segment."""
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def matches(path: str, globs: Iterable[str]) -> bool:
    return any(_regex(g).match(path) for g in globs)


def git(root: str, *args: str, check: bool = True) -> str:
    done = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, check=False)
    if check and done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or "git %s failed" % args[0])
    return done.stdout if done.returncode == 0 else ""


def is_git(root: str) -> bool:
    return git(root, "rev-parse", "--is-inside-work-tree", check=False).strip() == "true"


def list_files(root: str) -> list[str]:
    """Tracked plus untracked-not-ignored files under git, else a filtered walk."""
    if is_git(root):
        out = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        return sorted({p for p in out.split("\0") if p and os.path.isfile(os.path.join(root, p))})
    found = []
    for here, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for name in files:
            found.append(os.path.relpath(os.path.join(here, name), root).replace(os.sep, "/"))
    return sorted(found)


HASH = {".py", ".pyi", ".sh", ".bash", ".zsh", ".rb", ".r", ".jl", ".ex", ".exs", ".nim", ".ps1"}
SLASH = {
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".kts",
    ".scala",
    ".php",
    ".cs",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".cxx",
    ".hpp",
    ".hh",
    ".m",
    ".mm",
    ".swift",
    ".dart",
    ".zig",
    ".vue",
    ".svelte",
    ".css",
}
DASH = {".sql", ".lua", ".hs"}
LIFETIME = re.compile(r"'\w+(?![\w'])")  # Rust 'a: not a char literal
QUOTES = ("'", '"', "`", "'''", '"""')
PREFIXES = {"f", "r", "b", "u", "rb", "br", "fr", "rf"}
WORD = re.compile(r"\w+")
TRAILING_COMMA = re.compile(r",\s*[\)\]\}]")


def _prose(text: str) -> int:
    """Strings and comments cost their characters / 5 (min 1), so a base64
    blob costs what it weighs and a long word costs more than a short one."""
    return max(1, math.ceil(len(text.strip()) / 5))


def _close(text: str, i: int, q: str) -> int:
    """Index past the quote `q` closing a literal whose body starts at i, or
    -1: '...' and "..." must close on their line."""
    while i < len(text):
        if text[i] == "\\":
            i += 2
        elif text.startswith(q, i):
            return i + len(q)
        elif text[i] == "\n" and len(q) == 1 and q != "`":
            return -1
        else:
            i += 1
    return -1


def _string(body: str, ext: str, opener: str) -> int:
    """Literal text by _prose, interpolations (`opener`...}) as code."""
    lit, code, i = [], 0, 0
    while i < len(body):
        if opener == "{" and body[i : i + 2] in ("{{", "}}"):
            lit.append(body[i])
            i += 2
        elif opener and body.startswith(opener, i):
            depth, j = 1, i + len(opener)
            while j < len(body) and depth:
                depth += {"{": 1, "}": -1}.get(body[j], 0)
                j += 1
            code += count_tokens(body[i + len(opener) : j - (depth == 0)], ext)
            i = j
        else:
            lit.append(body[i])
            i += 1
    return _prose("".join(lit)) + code


def count_tokens(text: str, ext: str = "") -> int:
    """A small lexer for every language. Strings and comments cost chars/5,
    interpolations inside them are code; in code a word, identifier or number
    is 1 and each punctuation char is 1. Whitespace is free, and so is a
    trailing comma before a closer, because formatters add it."""
    marks = (
        ("#",) if ext in HASH else ("//", "/*") if ext in SLASH else ("--",) if ext in DASH else ()
    )
    n, i = 0, 0
    while i < len(text):
        mark = next((m for m in marks if text.startswith(m, i)), "")
        word = WORD.match(text, i)
        pre = word.group() if word and word.group().lower() in PREFIXES else ""
        k = i + len(pre)
        q = text[k : k + 3] if text[k : k + 3] in ('"""', "'''") else text[k : k + 1]
        end = _close(text, k + len(q), q) if q in QUOTES else -1
        if end > 0 and q == "'" and ext == ".rs" and LIFETIME.match(text, k):
            end = -1
        if text[i].isspace():
            i += 1
        elif mark:
            stop = "*/" if mark == "/*" else "\n"
            j = text.find(stop, i + len(mark))
            j = len(text) if j < 0 else j
            n, i = n + _prose(text[i + len(mark) : j]), j + len(stop)
        elif end > 0:
            opener = "{" if "f" in pre.lower() else "${" if q == "`" else ""
            n, i = n + _string(text[k + len(q) : end - len(q)], ext, opener), end
        elif word:
            n, i = n + 1, word.end()
        else:
            n, i = n + (not TRAILING_COMMA.match(text, i)), i + 1
    return n


def count_text(data: bytes, unit: str = "lines", ext: str = "") -> int:
    """Non-blank lines (blank ones are free) or tokens; binary counts zero."""
    if b"\0" in data[:8192]:
        return 0
    text = data.decode("utf-8", "replace")
    if unit == "tokens":
        return count_tokens(text, ext)
    return sum(1 for line in text.splitlines() if line.strip())


def count_file(root: str, path: str, unit: str = "lines") -> int:
    try:
        with open(os.path.join(root, path), "rb") as fh:
            return count_text(fh.read(), unit, os.path.splitext(path)[1].lower())
    except OSError:
        return 0


def classify(paths: Iterable[str], groups: Mapping[str, Mapping[str, list[str]]]) -> dict[str, str]:
    """path -> the first group (config order) whose extensions and `include`
    match and `exclude` does not."""
    out = {}
    for path in paths:
        for name, spec in groups.items():
            exts = spec.get("extensions")
            if exts and os.path.splitext(path)[1].lower() not in exts:
                continue
            if matches(path, spec.get("include", [])) and not matches(
                path, spec.get("exclude", [])
            ):
                out[path] = name
                break
    return out


def measure(
    root: str, groups: Mapping[str, Mapping[str, list[str]]], unit: str = "lines"
) -> dict[str, dict[str, int]]:
    """group -> {path: size} for the working tree."""
    out: dict[str, dict[str, int]] = {g: {} for g in groups}
    for path, group in classify(list_files(root), groups).items():
        out[group][path] = count_file(root, path, unit)
    return out


def changed_since(root: str, ref: str, unit: str = "lines") -> dict[str, int]:
    """path -> size at `ref` for every path changed since (new: 0)."""
    if not is_git(root):
        return {}
    git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    names = git(root, "diff", "-z", "--name-only", "--no-renames", ref).split("\0")
    names += git(root, "ls-files", "-z", "--others", "--exclude-standard").split("\0")
    out = {}
    for path in {n for n in names if n}:
        out[path] = count_text(
            show(root, ref, path) or b"", unit, os.path.splitext(path)[1].lower()
        )
    return out


def show(root: str, ref: str, path: str) -> bytes | None:
    """A file's contents at `ref`, or None if it did not exist there."""
    done = subprocess.run(
        ["git", "-C", root, "show", "%s:%s" % (ref, path)], capture_output=True, check=False
    )
    return done.stdout if done.returncode == 0 else None


SEAM = re.compile(
    r"(?:export\s+)?(?:default\s+)?(?:pub(?:\(\w+\))?\s+)?"
    r"(?:async\s+)?(def|class|function|func|fn|impl|interface|"
    r"struct|enum|trait|type|module|object)\b\s*([\w.$]*)"
)


def seams(text: str) -> list[tuple[int, str]]:
    """Top-level definitions as (1-based line, label): places to cut a file in
    two. Decorators directly above a definition move with it."""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        if not line or line[0].isspace():
            continue
        hit = SEAM.match(line)
        if not hit:
            continue
        start = i
        while start > 0 and lines[start - 1].startswith(("@", "#[")):
            start -= 1
        out.append((start + 1, ("%s %s" % hit.groups()).strip()))
    return out


def best_seams(text: str, limit: int = 3) -> list[tuple[int, str]]:
    """The seams nearest the middle, where a cut leaves two similar halves."""
    found = seams(text)[1:]  # the first definition is not a cut
    middle = len(text.splitlines()) / 2
    return sorted(sorted(found, key=lambda s: abs(s[0] - middle))[:limit])


def seam_sizes(text: str, unit: str, ext: str = "") -> dict[str, int]:
    """label -> size of each top-level definition, cut at the seams; lines
    before the first one are "(top)"."""
    lines = text.splitlines(keepends=True)
    cuts = [(1, "(top)")] + seams(text)
    out: dict[str, int] = {}
    for (start, label), (end, _) in zip(cuts, cuts[1:] + [(len(lines) + 1, "")]):
        part = "".join(lines[start - 1 : end - 1]).encode()
        out[label] = out.get(label, 0) + count_text(part, unit, ext)
    return out
