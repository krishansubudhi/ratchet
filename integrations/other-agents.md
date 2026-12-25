# Cursor, Windsurf, Cline, Codex CLI, aider, and friends

Every harness can do two things: read instructions, and run git. ratchet uses both.

1. **Instructions.** Paste the snippet from [`any-agent.md`](any-agent.md) into
   the file your agent reads at startup.
2. **A gate the agent cannot talk its way past.** Where the harness has a
   finish hook, use it. Otherwise the snippet is a request, not a block; for a
   hard block, opt into strict mode with a git pre-commit hook (below) or
   [pre-commit](https://pre-commit.com), and/or the
   [GitHub Action](github/README.md) in CI.

## Git pre-commit hook (no framework, opt-in strict mode)

This blocks every commit that grows code past the ceiling, including your
own, until code is deleted or a human runs `ratchet grant`.

```sh
cp integrations/git/pre-commit .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
```

The hook measures the working tree, not just the staged files. That is the
stricter choice: what you are about to leave behind must fit.

## Cursor

Create `.cursor/rules/ratchet.mdc`:

```markdown
---
description: Code-size budget
alwaysApply: true
---
<paste the snippet from any-agent.md>
```

Without a hook this is instruction-only. If you opted into the pre-commit
hook, it applies to Cursor's commits too.

## Codex CLI

Put the snippet in `AGENTS.md` at the repo root. Codex reads it on every run.
Instruction-only by default; opt into the pre-commit hook if you want a
commit it makes refused while over budget.

## aider

aider skips git hooks on its own commits by default, so wire ratchet in as its
test command. aider runs it after each change and shows the model any failure:

```yaml
# .aider.conf.yml
test-cmd: ratchet check
auto-test: true
read: AGENTS.md   # holding the snippet from any-agent.md
```

**Fix `.gitignore` before touching `.aider.conf.yml`, not after.** aider's own
`--gitignore` default (on unless disabled) writes a bare `.aider*` line to
`.gitignore` the first time it runs in a repo, and that pattern also matches
`.aider.conf.yml`. If you create or edit `.aider.conf.yml` while that line is
still there, aider silently drops the change ("Skipping edits to
.aider.conf.yml that matches gitignore spec") in the same response that
reports success — the model has already written its "wired" summary before
the skip happens, so it will confidently claim the file is in place when it
isn't. The fix has to land first, as its own edit: if `.gitignore` has a bare
`.aider*` line, narrow it (e.g. `.aider.chat.history.md`,
`.aider.tags.cache.v4/`) or add `.aider.conf.yml` back with a
`!.aider.conf.yml` line, *then* write `.aider.conf.yml`. Either way, `cat
.aider.conf.yml` afterward and require real content before reporting it wired
— don't trust the summary template to have gotten this right on its own.

If you already have a test command, chain the two with `ratchet check`
first: size is cheap to check and tells you to stop before you pay for a
slow test run that a refusal would have thrown away anyway.
`test-cmd: "ratchet check && pytest -q"`.

## Windsurf

Create `.windsurf/rules/ratchet.md`:

```markdown
---
trigger: always_on
---
<paste the snippet from any-agent.md>
```

`always_on` puts the snippet in context for every session. Do not use the
`glob`, `manual`, or `model_decision` triggers here: the budget has to be in
context when the agent decides it is finished, not only when it happens to
touch a matching file or remember to load the rule. Current Devin Desktop
builds read the same file from `.devin/rules/ratchet.md` and still import
`.windsurf/rules/`; pick one location, not both, so the snippet is not loaded
twice.

Without a hook this is instruction-only: the snippet tells the agent to run
`ratchet check` before it says a task is done. If you opted into the
pre-commit hook, it applies to Windsurf's commits too.

## Cline

Create `.muserules/ratchet.md` containing the snippet from
[`any-agent.md`](any-agent.md), with no frontmatter:

```markdown
<paste the snippet from any-agent.md>
```

Cline also reads the same file from `.cline/rules/ratchet.md`; it searches
both directories, so use one location, not both. Leave the frontmatter off:
a rule file without it is always active, while a `paths:` conditional would
scope the budget to matching files only. Check the rule is toggled on in
Cline's Rules panel. Cline reads a root `AGENTS.md` too, so if the snippet is
already there for Codex CLI, do not duplicate it in `.muserules/`.

Without a hook this is instruction-only: the snippet tells the agent to run
`ratchet check` before it says a task is done. If you opted into the
pre-commit hook, it applies to Cline's commits too.

## Anything else

If the harness lets you run a command when the agent finishes, run
`ratchet check --hook`: the refusal goes to stderr and the exit code is 2. For
a machine-readable result, run `ratchet check --json`.
