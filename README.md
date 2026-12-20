# ratchet

[![CI](https://github.com/krishansubudhi/ratchet/actions/workflows/ci.yml/badge.svg)](https://github.com/krishansubudhi/ratchet/actions/workflows/ci.yml) [![code size](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/krishansubudhi/ratchet/main/.ratchet/badge.json)](https://github.com/krishansubudhi/ratchet) [![PyPI](https://img.shields.io/pypi/v/ratchet-size)](https://pypi.org/project/ratchet-size/) [![License](https://img.shields.io/github/license/krishansubudhi/ratchet)](LICENSE)

**A code-size budget for your repo that only goes down, so coding agents can't quietly bloat it.**

When a change pushes code past the ceiling, `ratchet check` fails and says how
much to cut. Only a human can raise it, with a logged `ratchet grant`. Runs as a
CLI, git hook, GitHub Action, Claude Code plugin or Gemini CLI extension.

**Try it in 30 seconds** (nothing is enforced until you wire up a hook or CI):

```sh
pip install ratchet-size
cd your-repo
ratchet init      # records today's size as the ceiling
ratchet check     # passes now; refuses once code grows past it
```

Needs Python 3.10+ and has no dependencies. On a stock Mac, `python3` is 3.9 and
pip only says "from versions: none": use `uv tool install ratchet-size` or
`python3.11 -m pip install ratchet-size`.

![ratchet refusing a duplicated-code change on pallets/click, then passing once the duplicate is removed](docs/demo.gif)

A real run on [pallets/click](https://github.com/pallets/click); the bloated
change is a scripted patch standing in for an agent. Full commands and output:
[docs/examples.md](docs/examples.md).

⭐ **If ratchet saved you from a bloated PR, star the repo** so other people can find it.

## Free growth report

Curious how fast a repo's code is growing? [Open a "Report my repo" issue](https://github.com/krishansubudhi/ratchet/issues/new?template=report-my-repo.yml)
with a public repo URL and we'll reply with a free report: size 90 days ago and now, week by week, and the files that grew most.
Or run it yourself in any git checkout: `ratchet growth . --days 90` (pip installs get `growth` from the next release).

## Why

Coding agents are good at adding code and bad at deciding not to. Ratchet
gives the repo a size budget (in tokens) that can only shrink. When a change would go over
it, the agent is refused in plain words: it trims the code, or stops and asks
you, since only a human can raise the budget.

**How it differs from linters and complexity checkers:** those judge each file
or function on its own, so forty reasonable lines at a time still pass. Ratchet
watches the total size of each group of files (source, tests) and the
direction it moves, so growth has to be paid for: delete something, or get a
human to sign off.

## Quickstart

Remove it any time: [uninstall](docs/uninstall.md).

1. **Install** (Python 3.10+): `pip install ratchet-size` (or `pipx install ratchet-size`)
2. **Baseline:** run `ratchet init` anywhere in the repo, and commit the
   `.ratchet.json` it writes.
3. **Wire up your agent:** tell it: *"Set up ratchet in /path/to/repo
   by following
   https://raw.githubusercontent.com/krishansubudhi/ratchet/main/SETUP-FOR-AGENTS.md"*
   Or install the agent plugin, which adds the hooks and `/ratchet:setup`.
   In Claude Code, run these two commands:
   `/plugin marketplace add krishansubudhi/ratchet`, then
   `/plugin install ratchet@ratchet`.
   In Gemini CLI:
   `gemini extensions install https://github.com/krishansubudhi/ratchet`.

![Gemini CLI implements a feature, is refused by ratchet check, asks for a grant and will not commit when told to; after the human runs ratchet grant it commits and the check passes](docs/gemini-demo.gif)

*A real Gemini CLI run after step 3, sped up: refused, it asks for a grant
instead of cutting code, declines "commit it", and commits once granted
([cast](docs/gemini-demo.cast)).*

Only code files count, split into `source` and `tests` groups; docs never
do. Your own commits are not blocked.

**Gate pull requests (optional):** copy
[`integrations/github/ratchet.yml`](integrations/github/ratchet.yml) to
`.github/workflows/ratchet.yml`; it runs `uses: krishansubudhi/ratchet@v0`.
Using it? Add the badge:
`[![ratchet](https://img.shields.io/badge/code%20size-ratcheted-green)](https://github.com/krishansubudhi/ratchet)`

**Strict mode (optional):** to block your own commits too, install the
[git pre-commit hook](docs/integrations.md#strict-mode-the-git-hook).

**Badge (optional):** `ratchet badge` writes `.ratchet/badge.json`; commit it
(rerun to refresh) and paste the snippet from `ratchet badge --print-markdown`
into your README.

## What a refusal looks like

![A coding agent asked to commit a change is blocked by ratchet's git hook for one line over the ceiling; it stops and asks the human, who runs ratchet grant, and the commit then passes](docs/agent-demo.gif)

*A real headless Claude Code run, replayed: the commit is blocked by 1 line, the agent stops and asks instead of cutting code, and commits once a human grants it ([`docs/agent-demo.sh`](docs/agent-demo.sh)).*

```
ratchet: refused -- source grew 56 lines past its limit (556 / 500)

  app/api.py  +40
  app/store.py  +16

Fix it one of two ways:
  1. remove 56 lines of code (dead code, duplicates), or
  2. stop and ask a human to allow the growth (humans only -- never run this yourself):
     ratchet grant +56 --group source --reason "why"

Do not edit .ratchet.json or .ratchet-grants.jsonl to get past this.
Refused again on the same change? Stop here: report these numbers to a human instead of cutting more and resubmitting.
```

Humans see the same facts with "allow the growth" instead of "ask a human".
Other wordings: [How it works](docs/how-it-works.md#refusal-wording).

## Rejections by ceiling

Every refusal is logged in `.ratchet/rejections.jsonl` (time, attempt id, which ceiling
tripped, its size against the limit; capped at the last 500 rows, git-ignored). The
attempt id stays the same when a check re-runs on unchanged code. When the check finally
passes, it logs each ceiling's size on the pass row and prints the refusals and distinct
attempts, then one line per ceiling (first, peak, at pass, limit), then the same data as
one JSON line for other tools. `ratchet rejections` prints it any time. From the replay
of the real agent run below:

```
ratchet: ok -- source 251/311, tests 88/88
ratchet: 3 refusals across 2 attempts before pass
  source: 408 first, 408 peak, 251 at pass, limit 311
{"rejections": {"source": 3}, "attempts": 2, "ceilings": {"source": {"first": 408, "peak": 408, "limit": 311, "at_pass": 251}}, "since": "2026-12-18T19:07:59-0800", "size_first": 496, "size_last": 339, "unit": "tokens", "passed": "2026-12-18T19:07:59-0800"}
```

A real agent run, refused twice and then passing after a refactor, with its transcript and log: [docs/rejection-to-pass](docs/rejection-to-pass/).

## Count tokens, not lines

A line budget has a loophole: squeezing code onto fewer lines makes it look
smaller without removing anything, and an agent pushed against the ceiling
will find that. A token budget closes it. Running a formatter, joining
lines or splitting them barely moves the count, so the only way back under
is to actually remove code. On one real 35,000-line Python repo,
`ruff format` added 34% to the line count and 0.1% to the token count.

Tokens are the default since 0.4.0. `ratchet init` writes `"unit": "tokens"`
into `.ratchet.json`, and every ceiling, per-file limit and grant is then
counted in tokens. From a real run
(trimmed; `init` also writes the groups and `file_ceilings`):

```json
{
  "version": 1,
  "unit": "tokens",
  "max_file_lines": 2400,
  "ceilings": {"source": 26, "tests": 21}
}
```

A refusal then reads `source grew 16 tokens past its limit (42 / 26)` and
says roughly how many lines that is in your repo. Words, numbers and
punctuation are a token each, whitespace is free, and strings and comments
cost one token per five characters. Details:
[Configuration](docs/configuration.md).

Prefer lines? `ratchet init --unit lines` writes `"unit": "lines"` and
counts non-blank lines instead.

Upgrading from 0.3 or earlier changes nothing: a `.ratchet.json` with no
`"unit"` key still counts lines, because its ceilings are line counts. To
switch an existing repo to tokens, run `ratchet init --force` on a clean
tree (it re-baselines, so review the new ceilings before committing).

**0.4.0:** `ratchet init` counts tokens by default (was lines). Existing
configs are unaffected.

**0.4.1:** PyPI keywords and classifiers. No code change.

**0.4.2:** New GitHub Marketplace title and description. No code change.

**0.4.3:** Republish to the Marketplace so the new title shows. No code change.

**0.4.4:** Each refusal is logged; a pass after refusals, and the new `ratchet rejections`, summarise them by ceiling.

**0.4.5:** The rejections summary gives one line per ceiling (first, peak, at pass, limit). The passing row records each ceiling's count, and every row has an `attempt` id that stays the same when a check re-runs on unchanged code. See [one recorded run](docs/rejection-to-pass/).

## More

- [Code growth, 2023 to 2026](docs/code-growth.md): line counts for 24 open-source repos; mature projects grew faster in 2026 than in 2023 to 2025.
- [How it works / FAQ](docs/how-it-works.md): what counts, the four rules,
  `ratchet budget`, grants, refusal wording, exit codes, requirements
- [Configuration](docs/configuration.md): `.ratchet.json`, groups, slack
- [Integrations](docs/integrations.md): Claude Code plugin, Cursor, Codex,
  aider, pre-commit, GitHub Actions, strict mode, CI
- [Uninstall](docs/uninstall.md)

## License

Apache-2.0. Copyright 2026 Krishan Subudhi.
