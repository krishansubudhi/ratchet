# One rejection-to-pass run, recorded

A coding agent (headless Claude Code, `claude -p --model sonnet`) was asked to add a CSV export to a small Python repo with ratchet 0.4.4 installed from PyPI. The repo already had three report formats written as near-copies of each other. Ratchet's ceiling was the size on the day `ratchet init` ran. All edits were made by the agent. The script wrote the starting repo. The agent made every edit after that.

1. **Attempt 1, refused.** The agent pasted a fourth copy of the loop. `ratchet check`: `source grew 97 tokens past its limit (408 / 311)`.
2. **Attempt 2, refused.** The agent moved the shared row logic into two helpers. That cut the overage to `11 tokens (322 / 311)`. The refusal says to stop if the same change gets refused again, so the agent stopped and asked: grant the 11 tokens, or keep trimming?
3. **Second prompt: "keep trimming until ratchet check passes, without changing any output. Still no grants."** The script had this reply written in advance and sent it to the same session because the check still refused.
4. **Attempt 3, passed.** The agent rewrote all four formats as one-line calls to a single `_report()` helper: `ratchet: ok -- source 251/311`. This is 60 tokens under the old ceiling, so the check suggests `ratchet tighten`. The text, Markdown and TSV output stayed byte-for-byte the same (checked by running the old and new code on the same input).

The log has 3 source refusals, not 2. After the agent's second turn, the recording script ran `ratchet check` again on unchanged code, and that run was logged as its own row (rows 2 and 3 are identical). If you count attempts from the log, dedupe on `measured`.

Files: [transcript.txt](transcript.txt) (every command the script ran and its full output), [agent-steps.md](agent-steps.md) (each agent tool call and the ratchet output it saw), [rejections.jsonl](rejections.jsonl), [summary.json](summary.json), [final.diff](final.diff), [record.sh](record.sh) (re-run it; agent output will differ).
