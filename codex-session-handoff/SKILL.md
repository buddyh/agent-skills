---
name: codex-session-handoff
description: Recover working context from a prior Codex session (CLI or Desktop) by reading its JSONL rollout log and turning it into a clean handoff for Claude or another agent. Use when the user wants Claude to continue where Codex left off in the same repo, asks you to get up to speed on previous Codex work, wants to resume a Codex thread after an interruption, or needs help finding and summarizing the relevant rollout file in ~/.codex/sessions/.
---

# Codex Session Handoff

Recover the state of a prior Codex session, then confirm what actually exists in the current workspace before continuing.

## Workflow

### 1. Find the right session

Default to the current project path unless the user gives a specific rollout JSONL file.

Codex rollouts live under `~/.codex/sessions/YYYY/MM/DD/rollout-<ISO>-<sessionId>.jsonl`. Unlike Claude Code, Codex does not organize sessions by project path, so matching is done by reading the `session_meta.payload.cwd` from each file's header.

Run the helper script:

```bash
python3 scripts/codex_session_handoff.py --project-path "$PWD"
```

Useful variants:

```bash
python3 scripts/codex_session_handoff.py --project-path "$PWD" --list
python3 scripts/codex_session_handoff.py --project-path "$PWD" --date YYYY-MM-DD
python3 scripts/codex_session_handoff.py --session /path/to/rollout-*.jsonl
python3 scripts/codex_session_handoff.py --recent 10
python3 scripts/codex_session_handoff.py --project-path "$PWD" --contains "anchor phrase" --from-match
```

Use these defaults:

- Start with the current repo and the newest matching rollout.
- If the user implies "today", resolve that to the exact local date and pass `--date YYYY-MM-DD`.
- Read the last meaningful turns first. Do not read the entire rollout by default.
- Use `--list` when multiple Codex sessions exist for the same project and you want the candidate set before choosing one.
- Use `--recent` when the repo moved and the stored `cwd` no longer matches the current path.

**Important Codex-specific detail:** a single rollout can span many calendar days — Codex does not start a new file per IDE launch the way Claude does. The "latest session" for a repo may be a multi-week thread. Use `--contains` with a phrase from recent work to land at the right point inside it.

### 2. Read only the meaningful turns

The helper script already filters the noisy parts, but keep these rules in mind. Codex injects several flavors of non-user messages that the filter drops:

- `AGENTS.md` / `<INSTRUCTIONS>` blobs (reinjected at every context-compaction boundary, not just the first message)
- `<environment_context>` auto-stanzas written when the local date rolls over
- `<turn_aborted>` wrappers that appear whenever the user interrupts a turn
- `developer`-role messages
- `reasoning` items, `function_call` / `function_call_output` items, and `event_msg` envelopes (token_count, task_started, agent_message, etc.)

Default to the most recent meaningful turns only. Large rollouts should be narrowed before you read deeply.

If the rollout is large and the user wants a specific earlier point, ask for one anchor only:

- a distinctive phrase
- a short quoted line
- an approximate time

Prefer phrase matching over line numbers. Use `--contains "anchor phrase" --from-match` to jump to the relevant point without reading the full rollout.

### 3. Reconstruct the handoff

Summarize the session in this order:

1. The user's original goal
2. The options, decisions, or constraints already discussed
3. What actually happened in the session
4. What did not happen yet
5. The exact next step

Call out failures explicitly. If the session ended on an aborted turn, a tool error, or a compaction boundary, say so instead of implying the work completed. Codex rollouts routinely show a trail of `<turn_aborted>` entries near the tail — treat those as "user hit escape," not real input.

Pay attention to the `phase` label on assistant messages: `commentary` is think-aloud status; `final_answer` is the actual delivered output. When summarizing what Codex delivered, prioritize the most recent `final_answer`.

### 4. Verify the workspace separately

A Codex rollout tells you conversation state, not code state. Confirm the actual workspace before continuing:

- Check whether the repo exists and whether it is a git repository
- Inspect the file tree with `ls` or `rg --files`
- Run `git status --short` when git is present
- Read the touched files or run targeted verification when the session claims code was written

Codex's exec/patch-apply events mean code is more likely to have actually landed than in a Claude session, but still verify — the rollout records what Codex *tried*, not necessarily what succeeded.

### 5. Report back concisely

Your handoff should usually include:

- The selected rollout file
- The originator (`codex-tui`, `Codex Desktop`, etc.) and CLI version
- Whether the prior session was exploratory or implementation-focused
- Whether any code or files exist in the current workspace
- The unresolved next step

If you used an anchor phrase, also include the matched timestamp and make clear that the summary starts from that point rather than from the beginning of the session.

## Resources

### scripts/

- `codex_session_handoff.py`: Find relevant Codex rollout files, filter meaningful user and assistant turns, and print a compact handoff-oriented summary.
