#!/usr/bin/env bash
# Replay the four `ratchet check` runs of the recorded CSV session with this checkout's ratchet.
# report-N.txt is shop/report.py as the agent left it at each check, copied from agent-steps.md.
# Usage: docs/rejection-to-pass/replay/replay.sh   (prints the checks, then .ratchet/rejections.jsonl)
set -uo pipefail
H=$(cd "$(dirname "$0")" && pwd); export PYTHONPATH="$H/../../.."
W=$(mktemp -d); cd "$W" && mkdir shop tests && touch shop/__init__.py tests/__init__.py
git init -q && git config user.name Demo && git config user.email demo@example.com
cp "$H/report-0.txt" shop/report.py && cp "$H/test_report.txt" tests/test_report.py
python3 -m ratchet init >/dev/null && git add -A && git commit -qm base
for n in 1 2 2 3; do  # 2 twice: the recording script re-checked unchanged code
  cp "$H/report-$n.txt" shop/report.py; echo "\$ ratchet check   # report-$n.txt"
  python3 -m ratchet check | grep -E '^ratchet|^  [a-z]+:|^\{'
done
echo; cat .ratchet/rejections.jsonl
