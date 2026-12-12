# Copyright 2026 Krishan Subudhi
# SPDX-License-Identifier: Apache-2.0
"""`ratchet growth`: how fast a repo grew, read from git history alone."""

from __future__ import annotations

import os
import subprocess
import time

from . import config, measure
from .rules import n

DAY = 86400


def _blobs(root: str, sha: str) -> dict[str, str]:
    out = {}
    for rec in measure.git(root, "ls-tree", "-r", "-z", sha).split("\0"):
        meta, _, path = rec.partition("\t")
        if meta.split()[1:2] == ["blob"]:
            out[path] = meta.split()[2]
    return out


def report(path: str, days: int, now: float | None = None) -> str:
    root = measure.git(path, "rev-parse", "--show-toplevel", check=False).strip()
    if not root:
        raise RuntimeError("%s is not a git repository" % path)
    log = ["log", "-1", "--first-parent", "--format=%H %ct", "HEAD"]
    first = measure.git(root, *log[:1], *log[2:], "--max-parents=0", check=False).split()
    if not first:
        raise RuntimeError("%s has no commits" % path)
    now = now or time.time()
    text = measure.show(root, "HEAD", config.CONFIG)
    cfg = config.parse(text.decode()) if text else None
    groups = cfg["groups"] if cfg else config.default_groups(list(_blobs(root, "HEAD")))
    unit = cfg["unit"] if cfg else "tokens"
    points, note = [], ""
    for d in sorted({min(d, days) for d in range(0, days + 7, 7)}, reverse=True):
        hit = measure.git(root, *log, *(["--before=%d" % (now - d * DAY)] if d else [])).split()
        if not points and not hit:
            note = "Note: history covers only %d days.\n" % ((now - int(first[1])) / DAY)
            if measure.git(root, "rev-parse", "--is-shallow-repository").strip() == "true":
                note = "Note: this is a shallow clone, so the window may be cut short.\n"
        hit = hit or first
        if not points or points[-1][0] != hit[0]:
            points.append(hit)
    trees = [_blobs(root, sha) for sha, _ in points]
    where = measure.classify({p for t in trees for p in t}, groups)
    ext = {p: os.path.splitext(p)[1].lower() for p in where}
    keys = {(t[p], ext[p]) for t in trees for p in t if p in where}
    data = subprocess.run(
        ["git", "-C", root, "cat-file", "--batch"],
        input="".join({k[0] + "\n" for k in keys}).encode(),
        capture_output=True,
        check=True,
    ).stdout
    raw, i = {}, 0
    while i < len(data):
        nl = data.index(b"\n", i)
        sha, _, size = data[i:nl].decode().split()
        raw[sha], i = data[nl + 1 : nl + 1 + int(size)], nl + 2 + int(size)
    count = {k: measure.count_text(raw[k[0]], unit, k[1]) for k in keys}
    sizes = [{p: count[t[p], ext[p]] for p in t if p in where} for t in trees]
    totals = [sum(s.values()) for s in sizes]
    a, b = sizes[0], sizes[-1]
    at = [
        "%s %s" % (time.strftime("%Y-%m-%d", time.gmtime(int(ct))), sha[:7]) for sha, ct in points
    ]
    d = totals[-1] - totals[0]
    url = measure.git(root, "remote", "get-url", "origin", check=False).strip()
    name = "/".join(url.removesuffix(".git").replace(":", "/").split("/")[-2:]) if url else ""
    out = [
        "# How fast is %s growing? Last %d days" % (name or os.path.basename(root), days),
        "Counting %s (%s)." % (unit, "from .ratchet.json" if cfg else "default, no .ratchet.json"),
        note
        + "Size: %s -> %s (%s, %s) from %s to %s"
        % (
            n(totals[0]),
            n(totals[-1]),
            format(d, "+,"),
            "%+.1f%%" % (d * 100 / totals[0]) if totals[0] else "new",
            at[0],
            at[-1],
        ),
        "  "
        + ", ".join(
            "%s %s -> %s" % (g, *(n(sum(v for p, v in s.items() if where[p] == g)) for s in (a, b)))
            for g in groups
        ),
        "",
        "| week of | commit | size | change |",
        "|---|---|---|---|",
    ]
    for k, t in enumerate(totals):
        change = format(t - totals[k - 1], "+,") if k else ""
        out.append("| %s | %s | %s |" % (at[k].replace(" ", " | "), n(t), change))
    grew = sorted(((v - a.get(p, 0), p) for p, v in b.items() if v > a.get(p, 0)), reverse=True)
    out += ["", "Fastest-growing files:"]
    out += [
        "  %s  %s -> %s (%s)" % (p, n(a.get(p, 0)), n(b[p]), format(d, "+,")) for d, p in grew[:10]
    ]
    out += [
        "",
        "Cap it: add this step to a GitHub workflow, after actions/checkout with fetch-depth: 0:",
        "  - uses: krishansubudhi/ratchet@v0",
    ]
    return "\n".join(out)
