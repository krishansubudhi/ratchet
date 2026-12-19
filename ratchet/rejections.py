# Copyright 2026 Krishan Subudhi
# SPDX-License-Identifier: Apache-2.0
"""Each refusal before a pass, logged in .ratchet/; summarised per ceiling when it passes."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from collections import Counter
from typing import Any

from .rules import n
from .rules import totals as totals_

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
    if not got:
        return None
    by: dict[str, dict[str, Any]] = {}
    for r in got:
        c = by.setdefault(r["ceiling"], {"first": r["measured"], "peak": 0})
        c.update(peak=max(c["peak"], r["measured"]), limit=r["limit"])
        if passed and r["ceiling"] in log[-1].get("totals", {}):
            c["at_pass"] = log[-1]["totals"][r["ceiling"]]
    return {
        "rejections": dict(Counter(r["ceiling"] for r in got)),
        "attempts": len({r.get("attempt", r["ts"]) for r in got}),
        "ceilings": by,
        "since": got[0]["ts"],
        "size_first": got[0]["size"],
        "size_last": log[-1]["size"],
        "unit": unit,
        "passed": log[-1]["ts"] if passed else None,
    }


def render(s: dict[str, Any]) -> str:
    k, a = sum(s["rejections"].values()), s["attempts"]
    out = ["ratchet: %d refusal%s across %d attempt%s " % (k, "s" * (k != 1), a, "s" * (a != 1))]
    out[0] += "before pass" if s["passed"] else "so far, not passed yet"
    for g, c in s["ceilings"].items():
        at = "%s at pass, " % n(c["at_pass"]) if "at_pass" in c else ""
        out.append(
            "  %s: %s first, %s peak, %slimit %s"
            % (g, n(c["first"]), n(c["peak"]), at, n(c["limit"]))
        )
    return "\n".join([*out, json.dumps(s)])


def record(root: str, violations: list, sizes: dict, unit: str) -> dict[str, Any] | None:
    """Log this check; on the first pass after refusals, return their summary.
    Unchanged sizes give the same `attempt` id, so a re-check is not a new attempt."""
    log, ts = rows(root), time.strftime("%Y-%m-%dT%H:%M:%S%z")
    totals = totals_(sizes)
    size = sum(totals.values())
    attempt = hashlib.sha1(json.dumps(sizes, sort_keys=True).encode()).hexdigest()[:8]
    if not violations and (not log or "pass" in log[-1]):
        return None
    log += [
        {"ts": ts, "attempt": attempt, "ceiling": v.target, "measured": v.measured}
        | {"limit": v.ceiling, "size": size}
        for v in violations
    ] or [{"ts": ts, "attempt": attempt, "pass": True, "size": size, "totals": totals}]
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
