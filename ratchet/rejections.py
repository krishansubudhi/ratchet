# Copyright 2026 Krishan Subudhi
# SPDX-License-Identifier: Apache-2.0
"""Each refusal before a pass, logged in .ratchet/; summarised per ceiling when it passes."""

from __future__ import annotations

import contextlib
import json
import os
import time
from collections import Counter
from typing import Any

from .rules import n

LOG, KEEP = ".ratchet/rejections.jsonl", 500


def rows(root: str) -> list[dict[str, Any]]:
    got = []
    with contextlib.suppress(OSError), open(os.path.join(root, LOG)) as fh:
        for line in fh:
            with contextlib.suppress(ValueError, TypeError):
                got.append(dict(json.loads(line)))
    return got


def summary(log: list[dict[str, Any]], unit: str) -> dict[str, Any] | None:
    """The refusals since the last pass, or up to it if the last row is a pass."""
    passed = bool(log) and "pass" in log[-1]
    start = end = len(log) - passed
    while start and "pass" not in log[start - 1]:
        start -= 1
    got = log[start:end]
    return got and {
        "rejections": dict(Counter(r["ceiling"] for r in got)),
        "since": got[0]["ts"],
        "size_first": got[0]["size"],
        "size_last": log[-1]["size"],
        "unit": unit,
        "passed": log[-1]["ts"] if passed else None,
    }


def render(s: dict[str, Any]) -> str:
    return "ratchet: rejections by ceiling: %s; size %s -> %s %s %s\n%s" % (
        ", ".join("%s %d" % kv for kv in s["rejections"].items()),
        n(s["size_first"]),
        n(s["size_last"]),
        s["unit"],
        "before pass" if s["passed"] else "so far, not passed yet",
        json.dumps(s),
    )


def record(root: str, violations: list, size: int, unit: str) -> dict[str, Any] | None:
    """Log this check; on the first pass after refusals, return their summary."""
    log, ts = rows(root), time.strftime("%Y-%m-%dT%H:%M:%S%z")
    if not violations and (not log or "pass" in log[-1]):
        return None
    log += [
        {"ts": ts, "ceiling": v.target, "measured": v.measured, "limit": v.ceiling, "size": size}
        for v in violations
    ] or [{"ts": ts, "pass": True, "size": size}]
    d = os.path.join(root, ".ratchet/")
    with contextlib.suppress(OSError):
        os.makedirs(d, exist_ok=True)
        if not os.path.exists(g := d + ".gitignore"):
            with open(g, "w") as fh:
                fh.write("rejections.jsonl\n")
        with open(d + "tmp%d" % os.getpid(), "w") as fh:
            fh.writelines(json.dumps(r) + "\n" for r in log[-KEEP:])
        os.replace(fh.name, d + "rejections.jsonl")
    return None if violations else summary(log, unit)
