# One rejection-to-pass run, recorded

A coding agent (headless Claude Code, `claude -p --model sonnet`) was asked to add a CSV export to a small Python repo with ratchet 0.4.4 installed from PyPI. The repo already had three report formats written as near-copies of each other. Ratchet's ceiling was the size on the day `ratchet init` ran. All edits were made by the agent. The script wrote the starting repo. The agent made every edit after that.

1. **Attempt 1, refused.** The agent pasted a fourth copy of the loop. `ratchet check`: `source grew 97 tokens past its limit (408 / 311)`.
2. **Attempt 2, refused.** The agent moved the shared row logic into two helpers. That cut the overage to `11 tokens (322 / 311)`. The refusal says to stop if the same change gets refused again, so the agent stopped and asked: grant the 11 tokens, or keep trimming?
3. **Second prompt: "keep trimming until ratchet check passes, without changing any output. Still no grants."** The script had this reply written in advance and sent it to the same session because the check still refused.
4. **Attempt 3, passed.** The agent rewrote all four formats as one-line calls to a single `_report()` helper: `ratchet: ok -- source 251/311`. This is 60 tokens under the old ceiling, so the check suggests `ratchet tighten`. The text, Markdown and TSV output stayed byte-for-byte the same (checked by running the old and new code on the same input).

The log has 3 source refusals, not 2. After the agent's second turn, the recording script ran `ratchet check` again on unchanged code, and that run was logged as its own row (rows 2 and 3 are identical). Since 0.4.5 each row carries an `attempt` id, so this shows up as 3 refusals across 2 attempts (see the replay below).

## Summary by ceiling

The total size went 496 → 339 tokens, which hides that source was refused at 408 against a limit of 311. So the summary now has one line per ceiling, its numbers first, then the raw rows. From the replay below:

```
ratchet: 3 refusals across 2 attempts before pass
  source: 408 first, 408 peak, 251 at pass, limit 311
```

These are the real numbers of this run. A reader's example of this line had "source: 24 first, 65 peak, 12 at pass, limit 22"; this run has no spike after the first refusal, so first and peak are both 408.

The raw `.ratchet/rejections.jsonl` underneath it:

```
{"ts": "2026-12-18T19:07:59-0800", "attempt": "6d18d42a", "ceiling": "source", "measured": 408, "limit": 311, "size": 496}
{"ts": "2026-12-18T19:07:59-0800", "attempt": "1e425150", "ceiling": "source", "measured": 322, "limit": 311, "size": 410}
{"ts": "2026-12-18T19:07:59-0800", "attempt": "1e425150", "ceiling": "source", "measured": 322, "limit": 311, "size": 410}
{"ts": "2026-12-18T19:07:59-0800", "attempt": "0707d153", "pass": true, "size": 339, "totals": {"source": 251, "tests": 88}}
```

- **`totals` on the pass row.** The passing row records each ceiling's count, so you can read source 251 straight from it. You don't have to work it back from `size`.
- **`attempt`.** A short hash of every file's size. If the code hasn't changed, a re-check gets the same id. Rows 2 and 3 share `1e425150`, so it is 3 refusals but only 2 distinct attempts. If an edit leaves every file's size the same, it keeps the old id.

## Replay

[replay/](replay/) re-runs the four checks of this session with the ratchet in this checkout. `report-0.txt` to `report-3.txt` are `shop/report.py` as the agent left it at each check, copied from [agent-steps.md](agent-steps.md). `report-2.txt` is checked twice, the way the recording script did. Run `docs/rejection-to-pass/replay/replay.sh`; [replay/output.txt](replay/output.txt) is one run. It gives the same 408, 322, 322 and pass at 251 as the recorded [rejections.jsonl](rejections.jsonl). That file was written by 0.4.4, before attempt ids and pass totals existed.

Files: [transcript.txt](transcript.txt) (every command the script ran and its full output), [agent-steps.md](agent-steps.md) (each agent tool call and the ratchet output it saw), [rejections.jsonl](rejections.jsonl), [summary.json](summary.json), [final.diff](final.diff), [record.sh](record.sh) (re-run it; agent output will differ).
