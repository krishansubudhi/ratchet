# Copyright 2026 Krishan Subudhi
# SPDX-License-Identifier: Apache-2.0
"""The CLI end to end, on real git repos."""

import json
import subprocess
import sys

from ratchet import config
from ratchet.cli import main

from conftest import funcs


def run(repo, *args):
    if args[:1] == ("init",):
        args += ("--unit", "lines")
    return main(["-C", repo.path, *args])


def test_init_records_totals_and_oversized_files(repo, capsys):
    repo.write("src/pkg/big.py", funcs(300))  # 600 lines
    repo.write("testing/python/fixtures.py", funcs(10))  # pytest's layout: tests
    assert run(repo, "init") == 0 and "configured union merge" in capsys.readouterr().out
    assert repo.read(".gitattributes") == f"{config.GRANTS} merge=union\n"
    cfg = json.loads(repo.read(config.CONFIG))
    assert cfg["ceilings"] == {"source": 701, "tests": 30} and cfg["file_ceilings"] == {
        "src/pkg/big.py": 600
    }
    assert run(repo, "init") == 2 and run(repo, "init", "--force", "--slack", "5") == 0
    assert (
        "configured union merge" not in capsys.readouterr().out
        and json.loads(repo.read(config.CONFIG))["ceilings"]["source"] == 706
    )


def test_check_exit_codes_and_message(repo, capsys, monkeypatch):
    run(repo, "init")
    repo.commit()
    assert run(repo, "check") == 0
    assert "ratchet: ok" in capsys.readouterr().out
    repo.append("src/util.py", "Y = 2\nZ = 3\n")
    assert run(repo, "check") == 1
    out = capsys.readouterr().out
    assert out.startswith(
        "ratchet: refused -- source grew 2 lines past its limit (103 / 101)\n\n  src/util.py  +2\n"
    )
    assert "1. remove 2 lines of code" in out and "agents must ask" in out
    grant = 'ratchet grant +2 --group source --reason "why"\n'
    assert grant in out and "Stop here" not in out  # no agent rules for humans
    monkeypatch.setenv("GIT_INDEX_FILE", "x")  # git sets it in pre-commit
    monkeypatch.setenv("CLAUDECODE", "1")
    assert run(repo, "check") == 1
    out = capsys.readouterr().out
    assert (
        out.startswith("ratchet: commit blocked -- source grew 2 lines past")
        and "Do not edit .ratchet.json" in out
        and "never run this yourself" in out
    )
    assert out.endswith(
        "report these numbers to a human instead of cutting more and resubmitting.\n"
    )
    monkeypatch.setenv("RATCHET_AGENT", "0")
    assert run(repo, "check") == 1 and "Stop here" not in capsys.readouterr().out


def test_check_json(repo, capsys):
    run(repo, "init")
    repo.commit()
    repo.write("src/new.py", "a = 1\n")
    capsys.readouterr()
    assert run(repo, "check", "--json") == 1
    data = json.loads(capsys.readouterr().out)
    assert (data["ok"], data["violations"][0]["kind"], data["violations"][0]["over"]) == (
        False,
        "budget",
        1,
    )
    assert data["grew"]["source"] == [{"path": "src/new.py", "lines": 1}]


def test_split_suggests_seams(repo, capsys):
    run(repo, "init", "--max-file-lines", "100")
    repo.commit()
    repo.append("src/app.py", "def extra():\n    return 0\n")
    run(repo, "grant", "+2", "--reason", "r", "--by", "h")
    assert run(repo, "check") == 1
    out = capsys.readouterr().out
    assert (
        "src/app.py is 2 lines past its limit (102 / 100)" in out
        and "seams near the middle: line" in out
    )


def test_shrink_passes_and_tighten_banks_it(repo, capsys):
    run(repo, "init")
    repo.commit()
    repo.write("src/app.py", funcs(40))  # -20 lines
    assert run(repo, "check") == 0
    assert "ratchet tighten" in capsys.readouterr().out
    assert run(repo, "init", "--force") == 2  # never re-baseline a dirty tree
    assert "edit .ratchet.json and run `ratchet tighten`" in capsys.readouterr().err
    assert run(repo, "tighten", "--dry-run") == 0
    assert json.loads(repo.read(config.CONFIG))["ceilings"]["source"] == 101
    assert run(repo, "tighten") == 0
    assert json.loads(repo.read(config.CONFIG))["ceilings"]["source"] == 81
    repo.write("src/app.py", funcs(45))  # regrowing past the new floor
    assert run(repo, "check") == 1


def test_grant_is_logged_and_lets_growth_through(repo):
    run(repo, "init")
    base = repo.commit()
    repo.write("src/feature.py", funcs(10))
    assert run(repo, "check") == 1
    assert run(repo, "grant", "+20", "--reason", "new export feature", "--by", "alice") == 0
    log = config.load_grants(repo.path)
    assert len(log) == 1 and log[0]["target"] == "source" and log[0]["by"] == "alice"
    assert (log[0]["lines"], log[0]["before"], log[0]["after"]) == (20, 101, 121)
    assert run(repo, "check") == 0
    assert run(repo, "check", "--base", base) == 0
    run(repo, "grant", "+5", "--file", "src/feature.py", "--reason", "x", "--by", "bob")
    assert len(config.load_grants(repo.path)) == 2


def test_grant_needs_reason_and_by_defaults_to_git_user(repo, monkeypatch):
    run(repo, "init")
    assert run(repo, "grant", "+5", "--reason", " ", "--by", "a") == 2
    assert run(repo, "grant", "+5", "--group", "nope", "--reason", "x") == 2
    assert config.load_grants(repo.path) == []
    assert run(repo, "grant", "+5", "--reason", "x") == 0
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", repo.path + "/none")
    monkeypatch.setenv("USER", "carol")
    repo.git("config", "--unset", "user.name")
    assert run(repo, "grant", "+1", "--reason", "y") == 0
    assert [g["by"] for g in config.load_grants(repo.path)] == ["test", "carol"]


def test_base_catches_hand_edited_config(repo, capsys):
    run(repo, "init")
    base = repo.commit()
    repo.write("src/feature.py", funcs(10))
    cfg = json.loads(repo.read(config.CONFIG))
    cfg["ceilings"]["source"] += 50
    repo.write(config.CONFIG, json.dumps(cfg))
    assert run(repo, "check") == 0  # locally the edit "works"...
    capsys.readouterr()
    assert run(repo, "check", "--base", base) == 1  # ...review does not
    assert "source limit was raised to 151" in capsys.readouterr().out


def test_base_catches_rewritten_grants_log(repo, capsys):
    run(repo, "init")
    run(repo, "grant", "+5", "--reason", "x", "--by", "a")
    base = repo.commit()
    repo.write(config.GRANTS, "")
    assert run(repo, "check", "--base", base) == 1
    assert "grants log was edited" in capsys.readouterr().out


def test_errors_exit_2(repo, capsys):
    assert run(repo, "check") == 2  # no config yet
    assert "ratchet init" in capsys.readouterr().err
    run(repo, "init")
    repo.commit()
    assert run(repo, "check", "--base", "no-such-ref") == 2
    repo.append("README.md", "only docs changed\n")
    assert run(repo, "init", "--force") == 0


def test_works_without_git(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    assert main(["-C", str(tmp_path), "init"]) == 0
    assert main(["-C", str(tmp_path), "check"]) == 0
    (tmp_path / "b.py").write_text("y = 1\n")
    assert main(["-C", str(tmp_path), "check"]) == 1
    assert main(["growth", "/"]) == 2


def test_hook_mode_blocks_with_exit_2_then_lets_go(repo):
    run(repo, "init")
    repo.commit()
    repo.write("src/new.py", "a = 1\n")
    hook = [sys.executable, "-m", "ratchet", "-C", repo.path, "check", "--hook"]
    first = subprocess.run(hook, input="{}", capture_output=True, text=True)
    assert first.returncode == 2 and first.stdout == ""
    assert first.stderr.rstrip().endswith("cutting more and resubmitting.")
    again = subprocess.run(hook, input='{"stop_hook_active": true}', capture_output=True, text=True)
    assert again.returncode == 0
    repo.write("src/new.py", "")
    assert subprocess.run(hook, input=b"{}", capture_output=True).returncode == 0


def test_budget_shows_totals_remaining_and_is_always_ok(repo, capsys):
    run(repo, "init")
    repo.commit()
    assert run(repo, "budget") == 0
    out = capsys.readouterr().out
    assert "source 101/101 (0 left)" in out and "tests 10/10 (0 left)" in out
    assert run(repo, "budget", "--json") == 0
    data = json.loads(capsys.readouterr().out)
    assert (
        data["groups"]["source"] == {"lines": 101, "ceiling": 101, "remaining": 0}
        and data["over"] == {}
    )
    repo.append("src/util.py", "Y = 2\n")  # over budget: still a report, not a gate
    assert run(repo, "budget") == 0
    assert "source 102/101 (-1 left)" in capsys.readouterr().out


def test_budget_lists_files_near_the_per_file_cap(repo, capsys):
    run(repo, "init", "--max-file-lines", "110")
    repo.commit()
    assert run(repo, "budget") == 0
    out = capsys.readouterr().out
    assert "near the per-file cap:" in out and "src/app.py is 100/110 (10 left)" in out
    assert "src/util.py" not in out.split("near the per-file cap:")[1]


def test_budget_hook_warns_only_once_headroom_goes_negative(repo, capsys):
    run(repo, "init")
    repo.commit()
    assert run(repo, "budget", "--hook") == 0 and capsys.readouterr().err == ""
    repo.append("src/util.py", "Y = 2\nZ = 3\n")
    assert run(repo, "budget", "--hook") == 2
    assert "over budget mid-edit -- source +2" in capsys.readouterr().err


def test_budget_hook_never_blocks_on_a_missing_config(tmp_path, capsys):
    assert main(["-C", str(tmp_path), "budget", "--hook"]) == 0
    assert capsys.readouterr().err == ""


def test_badge_writes_shields_json_and_prints_markdown(repo, capsys):
    repo.write("src/big.py", funcs(600))
    run(repo, "init")
    run(repo, "badge")
    assert json.loads(repo.read(".ratchet/badge.json")) == {
        "schemaVersion": 1,
        "label": "code size",
        "color": "blue",
        "message": "1,301 lines",
    }
    assert run(repo, "badge", "--out", "x/b.json") == 0 and "1,301" in repo.read("x/b.json")
    repo.git("remote", "add", "origin", "git@github.com:me/proj.git")
    assert run(repo, "badge", "--print-markdown") == 0
    assert "raw.githubusercontent.com/me/proj/main/.ratchet/badge.json" in capsys.readouterr().out


def test_rejections_summarised_per_ceiling_with_attempts_and_pass_totals(repo, capsys, monkeypatch):
    run(repo, "init")
    repo.commit()
    repo.append("src/util.py", "Y = 2\nZ = 3\n")
    assert run(repo, "check") == 1 and run(repo, "check", "--json") == 1
    assert repo.read(".ratchet/.gitignore") == "rejections.jsonl\n"
    repo.append(".ratchet/rejections.jsonl", "{\n1\n")
    capsys.readouterr()
    assert (
        run(repo, "rejections") == 0
        and "source: 103 first, 103 peak, limit 101" in capsys.readouterr().out
    )
    repo.write("src/util.py", "Y = 2\n")
    assert run(repo, "check") == 0
    head, by, line = capsys.readouterr().out.splitlines()[-3:]
    assert head == "ratchet: 2 refusals across 1 attempt before pass"
    assert by == "  source: 103 first, 103 peak, 101 at pass, limit 101"
    log = [json.loads(r) for r in repo.read(".ratchet/rejections.jsonl").splitlines()[-3:]]
    assert log[0]["attempt"] == log[1]["attempt"] != log[2]["attempt"]
    assert log[2]["totals"]["source"] == 101 and json.loads(line)["passed"]
    assert run(repo, "check") == 0 and "rejections" not in capsys.readouterr().out
    assert run(repo, "rejections") == 0 and capsys.readouterr().out.endswith(line + "\n")
    monkeypatch.setattr("ratchet.rejections.KEEP", 3)
    repo.append("src/util.py", "V = 1\n" * 9)
    [run(repo, "check") for _ in range(4)]
    assert repo.read(".ratchet/rejections.jsonl").count("\n") == 3


def test_star_tip_shows_once_per_install_and_never_to_agents(repo, capsys, monkeypatch):
    run(repo, "init")
    monkeypatch.delenv("RATCHET_NO_TIP")
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setenv("CLAUDECODE", "1")
    assert run(repo, "check") == 0 and "star" not in capsys.readouterr().out
    monkeypatch.delenv("CLAUDECODE")
    assert run(repo, "check") == 0 and "a star helps" in capsys.readouterr().out
    assert run(repo, "check") == 0 and "star" not in capsys.readouterr().out
