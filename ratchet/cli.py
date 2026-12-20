# Copyright 2026 Krishan Subudhi
# SPDX-License-Identifier: Apache-2.0
"""Command line (see COMMANDS). Exit 0 ok, 1 refused, 2 error."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
from typing import Any, Sequence

from . import __version__, config, growth, measure, rejections, rules
from .badge import OUT, cmd_badge
from .rules import n

OK, REFUSED, ERROR = 0, 1, 2


def _union_merge(root: str) -> None:
    line, attr = config.GRANTS + " merge=union", os.path.join(root, ".gitattributes")
    if os.path.exists(attr) and line in [l.strip() for l in open(attr, encoding="utf-8")]:
        return
    with open(attr, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    print("configured union merge for %s in .gitattributes" % config.GRANTS)


def cmd_init(root: str, args: argparse.Namespace) -> int:
    exists = os.path.exists(os.path.join(root, config.CONFIG))
    if exists and not args.force:
        print("%s already exists; use --force to rewrite it" % config.CONFIG, file=sys.stderr)
        return ERROR
    cfg = config.scaffold(root, args.max_file_lines, args.slack, args.unit)
    ref = _default_ref(root) if exists else None
    if ref and measure.classify(measure.changed_since(root, ref), cfg["groups"]):
        print(
            "ratchet: uncommitted changes would be baked into the new ceilings; commit or stash them first. To change groups/excludes, edit %s and run `ratchet tighten`."
            % config.CONFIG,
            file=sys.stderr,
        )
        return ERROR
    config.save(root, cfg)
    _union_merge(root)
    print("wrote %s" % config.CONFIG)
    for group, cap in cfg["ceilings"].items():
        print("  %-8s ceiling %s %s" % (group, n(cap), args.unit))
    print(
        "  per-file limit %s %s, %d file(s) already over it recorded at their size"
        % (n(cfg["max_file_lines"]), args.unit, len(cfg["file_ceilings"]))
    )
    print("next: commit %s, then run `ratchet check` before every commit" % config.CONFIG)
    return OK


def _grew(
    root: str, ref: str | None, sizes: dict[str, dict[str, int]], unit: str = "lines"
) -> dict[str, list[tuple[str, int]]]:
    """group -> [(path, +size)], biggest first, against `ref`."""
    if ref is None:
        return {}
    try:
        before = measure.changed_since(root, ref, unit)
    except RuntimeError:
        return {}
    return {
        group: sorted(
            [(p, files[p] - before[p]) for p in files if p in before and files[p] > before[p]],
            key=lambda x: -x[1],
        )
        for group, files in sizes.items()
    }


def _default_ref(root: str) -> str | None:
    if not measure.is_git(root):
        return None
    ok = measure.git(root, "rev-parse", "--verify", "--quiet", "HEAD", check=False)
    return "HEAD" if ok.strip() else None


def _grant_hint(v: rules.Violation) -> str | None:
    if v.kind == "budget":
        return "ratchet grant +%d --group %s" % (v.over, v.target)
    if v.kind == "file-size":
        return "ratchet grant +%d --file %s" % (v.over, v.target[5:])
    return None


AGENT_ENV = ("CLAUDECODE", "CURSOR_AGENT", "GEMINI_CLI")


def agent_mode(hook: bool = False) -> bool:
    """Hook mode, a known agent's env var, or RATCHET_AGENT=1 (0 forces off)."""
    forced = os.environ.get("RATCHET_AGENT")
    if forced is not None:
        return forced not in ("", "0")
    return hook or any(os.environ.get(v) for v in AGENT_ENV)


def _seam_growth(root: str, ref: str, path: str, unit: str) -> list[tuple[str, int]]:
    """The top 3 definitions in `path` that grew since `ref`."""
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(os.path.join(root, path), encoding="utf-8", errors="replace") as fh:
            now = measure.seam_sizes(fh.read(), unit, ext)
    except OSError:
        return []
    old = (measure.show(root, ref, path) or b"").decode("utf-8", "replace")
    was = measure.seam_sizes(old, unit, ext)
    grew = [(k, v - was.get(k, 0)) for k, v in now.items() if v > was.get(k, 0)]
    return sorted(grew, key=lambda x: -x[1])[:3]


def _problem(result: dict[str, Any], v: rules.Violation, agent: bool, pad: str) -> list[str]:
    out = []
    for path, d in result["grew"].get(v.target, [])[:5]:
        out += [pad + "  %s  +%d" % (path, d)] + [
            pad + "      %s  +%d" % s for s in result.get("seams", {}).get(path, [])
        ]
    out += [
        pad + "  seams near the middle: " + ", ".join("line %d `%s`" % s for s in v.seams)
    ] * bool(v.seams)
    out += [""] * bool(out)
    if not (hint := _grant_hint(v)):
        return out + [pad + "Fix: " + v.fix]
    return out + [
        pad + "Fix it one of two ways:",
        pad + "  1. %s, or" % v.fix,
        pad
        + "  2. "
        + (
            "stop and ask a human to allow the growth (humans only -- never run this yourself):"
            if agent
            else "allow the growth (humans only -- agents must ask, never run this):"
        ),
        pad + '     %s --reason "why"' % hint,
    ]


def render(
    result: dict[str, Any], violations: Sequence[rules.Violation], agent: bool = False
) -> str:
    totals = result["totals"]
    if not violations:
        lines = [
            "ratchet: ok -- "
            + ", ".join("%s %s/%s" % (g, n(t["lines"]), n(t["ceiling"])) for g, t in totals.items())
        ]
        room = sum(t["ceiling"] - t["lines"] for t in totals.values())
        if room > result["slack"] * len(totals):
            lines.append("  the code shrank: run `ratchet tighten` and commit to bank it")
        return "\n".join(lines)
    head = "ratchet: %s -- " % ("commit blocked" if os.environ.get("GIT_INDEX_FILE") else "refused")
    if len(violations) == 1:
        out = [head + violations[0].message, ""] + _problem(result, violations[0], agent, "")
    else:
        out = [head + "%d problems" % len(violations)]
        for i, v in enumerate(violations, 1):
            out += ["", "%d. %s" % (i, v.message)] + _problem(result, v, agent, "   ")
    if agent:
        out += [
            "",
            "Do not edit %s or %s to get past this." % (config.CONFIG, config.GRANTS),
            "Refused again on the same change? "
            "Stop here: report these numbers to a human instead of cutting "
            "more and resubmitting.",
        ]
    return "\n".join(out)


def cmd_check(root: str, args: argparse.Namespace) -> int:
    cfg = config.load(root)
    unit = cfg["unit"]
    sizes = measure.measure(root, cfg["groups"], unit)
    base = None
    base_log: list[dict[str, Any]] = []
    log = config.load_grants(root)
    if args.base:
        try:
            measure.git(root, "rev-parse", "--verify", "--quiet", args.base + "^{commit}")
        except RuntimeError:
            raise config.ConfigError(
                "--base %s is not a commit here (in CI, fetch full history)" % args.base
            ) from None
        text = measure.show(root, args.base, config.CONFIG)
        base = (
            config.parse(text.decode(), "%s:%s" % (args.base, config.CONFIG))
            if text is not None
            else None
        )
        base_log = config.parse_grants(
            (measure.show(root, args.base, config.GRANTS) or b"").decode()
        )
    violations = rules.check(cfg, sizes, base, base_log, log)
    if unit == "tokens" and violations:
        sized = measure.measure(root, cfg["groups"])
        per_line = sum(rules.totals(sizes).values()) / max(1, sum(rules.totals(sized).values()))
        violations = rules.check(cfg, sizes, base, base_log, log, per_line)
    for v in violations:
        if v.kind == "file-size":
            try:
                with open(
                    os.path.join(root, v.target[5:]), encoding="utf-8", errors="replace"
                ) as fh:
                    v.seams = measure.best_seams(fh.read())
            except OSError:
                pass
    caps = rules.effective(cfg, base, log[len(base_log) :] if base else [])
    against = args.base or _default_ref(root)
    result = {
        "ok": not violations,
        "against": against,
        "slack": int(cfg["slack"]),
        "totals": {g: {"lines": t, "ceiling": caps[g]} for g, t in rules.totals(sizes).items()},
        "grew": {g: v for g, v in _grew(root, against, sizes, unit).items() if v},
    }
    if unit == "tokens" and violations and against:
        result["seams"] = {
            p: _seam_growth(root, against, p, unit)
            for grew in result["grew"].values()
            for p, _ in grew
        }
    note = rejections.record(root, violations, sizes, unit)
    if args.json:
        payload = dict(
            result,
            unit=unit,
            violations=[v.to_dict() for v in violations],
            grew={g: [{"path": p, "lines": d} for p, d in v] for g, v in result["grew"].items()},
            rejections=note,
        )
        print(json.dumps(payload, indent=2))
    else:
        print(render(result, violations, agent_mode(args.hook)))
        if note:
            print(rejections.render(note))
        if not violations and not agent_mode(args.hook):
            _star_tip()
    return REFUSED if violations else OK


def _star_tip() -> None:
    """Once per install, after a human's first passing check; RATCHET_NO_TIP=1 or CI skips it."""
    if os.environ.get("RATCHET_NO_TIP") or os.environ.get("CI"):
        return
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    try:
        os.makedirs(os.path.join(home, "ratchet"), exist_ok=True)
        open(os.path.join(home, "ratchet", "tip-shown"), "x").close()
    except OSError:
        return
    print(
        "\ntip: if ratchet keeps your repo lean, a star helps others find it:"
        " https://github.com/krishansubudhi/ratchet (shown once; RATCHET_NO_TIP=1 hides it)"
    )


def _budget(root: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """Current vs ceiling per group, plus files near a per-file cap. Cheap."""
    sizes = measure.measure(root, cfg["groups"], cfg["unit"])
    totals_ = rules.totals(sizes)
    groups = {
        g: {"lines": totals_.get(g, 0), "ceiling": int(c), "remaining": int(c) - totals_.get(g, 0)}
        for g, c in cfg["ceilings"].items()
    }
    over = {g: -v["remaining"] for g, v in groups.items() if v["remaining"] < 0}
    return {"groups": groups, "near_files": rules.near_files(cfg, sizes), "over": over}


def render_budget(data: dict[str, Any]) -> str:
    parts = [
        "%s %s/%s (%s left)" % (g, n(v["lines"]), n(v["ceiling"]), n(v["remaining"]))
        for g, v in data["groups"].items()
    ]
    out = ["ratchet budget -- " + ", ".join(parts)]
    if data["near_files"]:
        out.append("near the per-file cap:")
        for path, lines, cap in data["near_files"][:5]:
            out.append("  %s is %s/%s (%s left)" % (path, n(lines), n(cap), n(cap - lines)))
    return "\n".join(out)


def cmd_budget(root: str, args: argparse.Namespace) -> int:
    data = _budget(root, config.load(root))
    if args.json:
        print(
            json.dumps(
                dict(
                    data,
                    near_files=[
                        {"path": p, "lines": lines, "cap": cap}
                        for p, lines, cap in data["near_files"]
                    ],
                ),
                indent=2,
            )
        )
    else:
        print(render_budget(data))
    return OK


def cmd_budget_hook(root: str, args: argparse.Namespace) -> int:
    """PostToolUse meter: silent with headroom, a warning once negative."""
    try:
        data = _budget(root, config.load(root))
    except (config.ConfigError, RuntimeError):
        return OK
    if not data["over"]:
        return OK
    print(
        "ratchet: over budget mid-edit -- %s; shrink before you try to "
        "stop, don't wait for the refusal"
        % ", ".join("%s +%s" % (g, n(o)) for g, o in data["over"].items()),
        file=sys.stderr,
    )
    return 2


def _hook_retry() -> bool:
    """Claude Code's `stop_hook_active`: a second stop after a refusal."""
    if sys.stdin is None or sys.stdin.isatty():
        return False
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except (ValueError, OSError):
        return False
    return isinstance(event, dict) and bool(event.get("stop_hook_active"))


def cmd_hook(root: str, args: argparse.Namespace) -> int:
    """Exit 2 + stderr is "blocked, show the model why"; errors exit 0."""
    if _hook_retry():
        print(
            "ratchet: still over budget after a retry; stop here and tell "
            "the human what grew and whether a grant is needed",
            file=sys.stderr,
        )
        return OK
    try:
        with contextlib.redirect_stdout(sys.stderr):
            code = cmd_check(root, args)
    except (config.ConfigError, RuntimeError) as exc:
        print("ratchet: error: %s" % exc, file=sys.stderr)
        code = OK
    return 2 if code == REFUSED else OK


def _amount(text: str) -> int:
    try:
        value = int(text.lstrip("+"))
    except ValueError:
        raise argparse.ArgumentTypeError("expected +N, got %r" % text) from None
    if value < 1:
        raise argparse.ArgumentTypeError("a grant is at least +1")
    return value


def cmd_grant(root: str, args: argparse.Namespace) -> int:
    args.by = (
        args.by
        or measure.git(root, "config", "user.name", check=False).strip()
        or os.environ.get("USER", "")
    )
    if not args.reason.strip() or not args.by.strip():
        print("a grant needs a real --reason and --by", file=sys.stderr)
        return ERROR
    cfg = config.load(root)
    if args.file:
        path = args.file.replace(os.sep, "/")
        target = "file:" + path
        before = rules.file_limit(cfg, path)
        cfg["file_ceilings"][path] = before + args.amount
    elif args.max_file_lines:
        target, before = "max_file_lines", int(cfg["max_file_lines"])
        cfg["max_file_lines"] = before + args.amount
    else:
        target = args.group
        if target not in cfg["ceilings"]:
            print(
                "no group %r; groups are: %s" % (target, ", ".join(cfg["ceilings"])),
                file=sys.stderr,
            )
            return ERROR
        before = int(cfg["ceilings"][target])
        cfg["ceilings"][target] = before + args.amount
    config.append_grant(
        root,
        {
            "ts": config.now_utc(),
            "target": target,
            "lines": args.amount,
            "before": before,
            "after": before + args.amount,
            "reason": args.reason.strip(),
            "by": args.by.strip(),
        },
    )
    config.save(root, cfg)
    print(
        "granted +%d to %s (%s -> %s), logged in %s"
        % (args.amount, target, n(before), n(before + args.amount), config.GRANTS)
    )
    print("commit %s and %s together" % (config.CONFIG, config.GRANTS))
    return OK


def cmd_tighten(root: str, args: argparse.Namespace) -> int:
    cfg = config.load(root)
    new, notes = rules.tighten(cfg, measure.measure(root, cfg["groups"], cfg["unit"]))
    if not notes:
        print("nothing to tighten: every ceiling already fits the code")
        return OK
    if not args.dry_run:
        config.save(root, new)
    print("\n  ".join(["would tighten:" if args.dry_run else "tightened:"] + notes))
    return OK


def cmd_rejections(root: str, args: argparse.Namespace) -> int:
    s = rejections.summary(rejections.rows(root), config.load(root)["unit"])
    print(rejections.render(s) if s else "ratchet: no rejections logged")
    return OK


def cmd_growth(args: argparse.Namespace) -> int:
    print(growth.report(os.path.join(args.dir, args.path), args.days))
    return OK


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ratchet", description="A code-size budget that only goes down."
    )
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("-C", dest="dir", default=".", help="run as if started in DIR")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="scan the repo and write %s" % config.CONFIG)
    s.add_argument(
        "--max-file-lines",
        type=int,
        default=None,
        help="per-file limit (default: 400 lines, or that many lines' worth of tokens)",
    )
    s.add_argument(
        "--slack", type=int, default=0, help="headroom kept above the measured totals, in --unit"
    )
    s.add_argument("--force", action="store_true")
    s.add_argument(
        "--unit",
        choices=config.UNITS,
        default="tokens",
        help="what the caps count (default: tokens)",
    )

    s = sub.add_parser("check", help="refuse growth past the ceilings")
    s.add_argument(
        "--base", metavar="REF", help="also refuse limit raises not paid for by grants since REF"
    )
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.add_argument(
        "--hook", action="store_true", help="agent-hook mode: report on stderr, exit 2 when refused"
    )

    s = sub.add_parser(
        "budget", help="current vs ceiling and remaining headroom per group -- fast, no tests run"
    )
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.add_argument(
        "--hook",
        action="store_true",
        help="PostToolUse mode: one short warning if headroom just went negative, else silent",
    )

    s = sub.add_parser("grant", help="(humans) allow N more lines, logged")
    s.add_argument("amount", type=_amount, metavar="+N")
    where = s.add_mutually_exclusive_group()
    where.add_argument("--group", default="source")
    where.add_argument("--file", metavar="PATH")
    where.add_argument(
        "--max-file-lines", action="store_true", help="raise the per-file limit itself"
    )
    s.add_argument("--reason", required=True)
    s.add_argument("--by", help="default: git config user.name, else $USER")

    s = sub.add_parser("badge", help="write a shields.io badge of the code size")
    s.add_argument("--out", default=OUT, help="default: %s" % OUT)
    s.add_argument("--print-markdown", action="store_true", help="print the README snippet")

    s = sub.add_parser("tighten", help="lower ceilings to what the code measures")
    s.add_argument("--dry-run", action="store_true")

    s = sub.add_parser("growth", help="report how fast a git repo grew; no config needed")
    s.add_argument("path", nargs="?", default=".")
    s.add_argument("--days", type=int, default=90)
    sub.add_parser("rejections", help="refusals per ceiling since the last pass")
    return p


COMMANDS = {
    "init": cmd_init,
    "check": cmd_check,
    "budget": cmd_budget,
    "grant": cmd_grant,
    "tighten": cmd_tighten,
    "badge": cmd_badge,
    "growth": cmd_growth,
    "rejections": cmd_rejections,
}


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.cmd == "growth":
            return cmd_growth(args)
        root = os.path.abspath(args.dir) if args.cmd == "init" else config.find_root(args.dir)
        if args.cmd == "init" and measure.is_git(root):
            root = measure.git(root, "rev-parse", "--show-toplevel").strip()
        if args.cmd in ("check", "budget") and args.hook:
            return (cmd_hook if args.cmd == "check" else cmd_budget_hook)(root, args)
        return COMMANDS[args.cmd](root, args)
    except (config.ConfigError, RuntimeError) as exc:
        print("ratchet: error: %s" % exc, file=sys.stderr)
        return ERROR
