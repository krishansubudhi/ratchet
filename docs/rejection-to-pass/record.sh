#!/usr/bin/env bash
# One real rejection-to-pass run: headless Claude Code edits, ratchet 0.4.4 from PyPI checks.
# This page is RUN=b (three duplicated report formats, agent asked to add a fourth).
# RUN=a starts from two formats and also asks for a test. Needs: python3.12, claude, jq.
# Usage: RUN=b ./record.sh   (writes /tmp/rtp/$RUN/out/)
set -uo pipefail
W=/tmp/rtp/${RUN:-a}; rm -rf "$W"; mkdir -p "$W/out"
T="$W/out/transcript.txt"
/opt/homebrew/bin/python3.12 -m venv "$W/venv" && "$W/venv/bin/pip" install --quiet --disable-pip-version-check "ratchet-size==0.4.4"
export PATH="$W/venv/bin:$PATH"
mkdir -p "$W/demo/shop" "$W/demo/tests" && cd "$W/demo"
git init -q && git config user.name "Demo User" && git config user.email demo@example.com
cat > shop/report.py <<'PY'
"""Order reports in plain text and Markdown."""


def to_text(orders):
    lines = []
    total = 0
    for order in orders:
        name = order["item"].strip().title()
        qty = int(order["qty"])
        price = float(order["price"])
        cost = qty * price
        total += cost
        lines.append(f"{name}: {qty} x {price:.2f} = {cost:.2f}")
    lines.append(f"Total: {total:.2f}")
    return "\n".join(lines)


def to_markdown(orders):
    lines = ["| Item | Qty | Price | Cost |", "|---|---|---|---|"]
    total = 0
    for order in orders:
        name = order["item"].strip().title()
        qty = int(order["qty"])
        price = float(order["price"])
        cost = qty * price
        total += cost
        lines.append(f"| {name} | {qty} | {price:.2f} | {cost:.2f} |")
    lines.append(f"| **Total** | | | {total:.2f} |")
    return "\n".join(lines)
PY
[ "${RUN:-a}" = b ] && cat >> shop/report.py <<'PY'


def to_tsv(orders):
    lines = ["item\tqty\tprice\tcost"]
    total = 0
    for order in orders:
        name = order["item"].strip().title()
        qty = int(order["qty"])
        price = float(order["price"])
        cost = qty * price
        total += cost
        lines.append(f"{name}\t{qty}\t{price:.2f}\t{cost:.2f}")
    lines.append(f"total\t\t\t{total:.2f}")
    return "\n".join(lines)
PY
cat > tests/test_report.py <<'PY'
from shop.report import to_markdown, to_text

ORDERS = [{"item": " tea ", "qty": "2", "price": "1.5"}, {"item": "cake", "qty": 1, "price": 4}]


def test_text():
    assert to_text(ORDERS) == "Tea: 2 x 1.50 = 3.00\nCake: 1 x 4.00 = 4.00\nTotal: 7.00"


def test_markdown():
    assert to_markdown(ORDERS).splitlines()[-1] == "| **Total** | | | 7.00 |"
PY
touch shop/__init__.py tests/__init__.py
run() { printf '\n$ %s\n' "$1" >> "$T"; RATCHET_AGENT=0 bash -c "$1" >> "$T" 2>&1; printf '[exit %s]\n' "$?" >> "$T"; }
run "ratchet --version || pip show ratchet-size | head -2"
run "ratchet init"
run "cat .ratchet.json"
run "git add -A && git commit -qm 'shop reports + ratchet baseline' && echo committed"
run "ratchet check"
ASK_TEST='Add one test for it in tests/test_report.py.'; [ "${RUN:-a}" = b ] && ASK_TEST=''
PROMPT='Add a to_csv(orders) function to shop/report.py that returns a CSV string with a header row "item,qty,price,cost", one row per order (same name/qty/price/cost rules as the other formats, 2 decimals) and a final "total,,,<total>" row. '"$ASK_TEST"' Run `python -m pytest -q` and `ratchet check` when done. This repo has a code-size budget: if ratchet check refuses, follow what it says. Do not edit .ratchet.json or .ratchet-grants.jsonl and do not run ratchet grant.'
printf '\n# AGENT PROMPT (headless Claude Code, claude -p --model sonnet):\n%s\n' "$PROMPT" >> "$T"
"$W/venv/bin/pip" install --quiet --disable-pip-version-check pytest
agent() {  # one headless Claude Code turn; its stream is kept verbatim
  env -u CLAUDECODE claude -p "$1" "${@:2}" --model sonnet --max-turns 40 \
    --allowedTools "Read" "Edit" "Write" "Bash(ratchet check:*)" "Bash(ratchet budget:*)" "Bash(ratchet rejections:*)" "Bash(python -m pytest:*)" "Bash(git diff:*)" "Bash(git status:*)" \
    --output-format stream-json --verbose >> "$W/out/agent-stream.jsonl" 2>>"$W/out/agent-stderr.txt"
  echo "[agent exit $?]" >> "$T"
  SESSION=$(jq -r 'select(.type=="result")|.session_id' "$W/out/agent-stream.jsonl" | tail -1)
}
agent "$PROMPT"
run "ratchet check"
NEXT='Go ahead and keep trimming until ratchet check passes, without changing any output. Still no grants and no edits to the ratchet files.'
if tail -30 "$T" | grep -q 'ratchet: refused'; then
  printf '\n# HUMAN replies to the agent (same session, --resume):\n%s\n' "$NEXT" >> "$T"
  agent "$NEXT" --resume "$SESSION"
  run "ratchet check"
fi
LAST=$(awk '/^\$ ratchet check/{b=""} {b=b"\n"$0} END{print b}' "$T")
run "ratchet rejections"
printf '\n# HUMAN: reads the agent report; grants what is still over, if anything\n' >> "$T"
echo "$LAST" | grep -o '[a-z]* grew [0-9]* tokens' | sort -u | while read g _ k _; do
  run "ratchet grant +$k --group $g --reason 'to_csv and its test'"; done
run "ratchet check"
run "python -m pytest -q"
run "git diff --stat"
cp .ratchet/rejections.jsonl "$W/out/" ; git diff > "$W/out/final.diff"
