# Copyright 2026 Krishan Subudhi
# SPDX-License-Identifier: Apache-2.0
"""Token mode: one language-agnostic counter, refusals in tokens."""

import json
import os

import pytest

from ratchet import config
from ratchet.measure import count_text, count_tokens, seam_sizes

from conftest import run


with open(os.path.join(os.path.dirname(__file__), "token_corpus.json")) as fh:
    CORPUS = json.load(fh)


def test_layout_is_free():
    assert count_tokens("f(\n    a,\n    b,\n)\n") == count_tokens("f(a, b)\n") == 6
    assert count_tokens("x = 1\n\n\n\ny = 2\n") == 6
    assert count_tokens("# three word comment", ".py") == 4
    assert count_text(b"a\0b", "tokens") == 0


def test_other_languages():
    assert count_tokens("const x = foo(a, b);\n") == 10
    assert count_tokens("func add(a int, b int) int {\n\treturn a + b\n}\n") == 16


@pytest.mark.parametrize("case", CORPUS, ids=[c["name"] for c in CORPUS])
def test_corpus(case):
    assert count_tokens(case["code"], case["ext"]) == case["tokens"]


def test_corpus_pairs_are_consistent():
    by_name = {c["name"]: c for c in CORPUS}
    pairs = [(n, n.replace(" packed", " unpacked")) for n in by_name if n.endswith(" packed")]
    pairs += [("comprehension packed", "loop unpacked")]
    pairs = [(a, b) for a, b in pairs if b in by_name]
    assert len(pairs) == 4
    for a, b in pairs:
        diff = by_name[a]["tokens"] - by_name[b]["tokens"]
        assert (
            count_tokens(by_name[a]["code"], ".py") - count_tokens(by_name[b]["code"], ".py")
            == diff
        )


def test_seam_sizes():
    assert seam_sizes("import os\ndef f():\n    return 1\n", "tokens") == {"(top)": 2, "def f": 7}


def test_budget_breach_in_tokens(repo, capsys):
    assert run(repo, "init") == 0
    assert "source   ceiling 353 tokens" in capsys.readouterr().out
    repo.commit()
    repo.append("src/app.py", "def extra():\n    return 0\n")
    assert run(repo, "check") == 1
    out = capsys.readouterr().out
    assert "source grew 7 tokens past its limit (360 / 353)" in out
    assert "tokens/line" in out and "      def extra  +7\n" in out
    assert run(repo, "check", "--json") == 1
    assert json.loads(capsys.readouterr().out)["unit"] == "tokens"
    head = repo.commit()
    assert run(repo, "growth") == 0 and "Counting tokens" in capsys.readouterr().out
    assert repo.git("status", "--porcelain") == "" and repo.git("rev-parse", "HEAD") == head + "\n"


def test_init_defaults_to_tokens_and_scales_file_limit(repo, capsys):
    assert run(repo, "init") == 0
    cfg = json.loads(repo.read(".ratchet.json"))
    assert cfg["unit"] == "tokens" and cfg["max_file_lines"] > 400
    assert cfg["max_file_lines"] % 100 == 0
    assert run(repo, "init", "--force", "--unit", "lines") == 0
    cfg = json.loads(repo.read(".ratchet.json"))
    assert cfg["max_file_lines"] == 400
    del cfg["unit"]  # configs from before 0.4.0 count lines
    repo.write(config.CONFIG, json.dumps(cfg))
    repo.commit()
    assert run(repo, "budget") == 0
    assert "source %d/" % cfg["ceilings"]["source"] in capsys.readouterr().out


def test_file_breach_in_tokens(repo, capsys):
    run(repo, "init", "--max-file-lines", "352")
    repo.commit()
    repo.append("src/app.py", "def extra():\n    return 0\n")
    run(repo, "grant", "+7", "--reason", "r", "--by", "h")
    assert run(repo, "check") == 1
    out = capsys.readouterr().out
    assert "src/app.py is 5 tokens past its limit (357 / 352) (~102 lines)" in out


def test_bad_unit(repo):
    run(repo, "init")
    cfg = json.loads(repo.read(config.CONFIG))
    repo.write(config.CONFIG, json.dumps(dict(cfg, unit="words")))
    assert run(repo, "check") == 2
