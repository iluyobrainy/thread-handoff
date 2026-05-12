---
name: thread-handoff
description: Create portable handoff documents for continuing a Codex project in a new thread. Use when the user asks to use thread-handoff, hand off this project, create context docs, export this session, continue in a new thread, prepare a new Codex thread, make HANDOFF_DOCUMENTS, or provide a session ID or Codex deeplink to preserve project/thread context.
---

# Thread Handoff

## Overview

Create `HANDOFF_DOCUMENTS/` in the current working directory so a future Codex thread can continue the project with the important context from this thread or a provided Codex session.

This skill does not require a separate LLM provider. Use the active Codex model to summarize and refine the generated Markdown. Use the bundled script only to collect local facts, redact sensitive text, and create the document scaffold.

## Quick Start

Run the bundled script from the skill directory:

```bash
python scripts/thread_handoff.py create --cwd "<project-directory>"
```

If the user provides a session ID:

```bash
python scripts/thread_handoff.py create --cwd "<project-directory>" --session "<session-id>"
```

If the user provides a Codex deeplink:

```bash
python scripts/thread_handoff.py create --cwd "<project-directory>" --deeplink "<deeplink>"
```

The default output is `<project-directory>/HANDOFF_DOCUMENTS`.

## Source Selection

- If the user provides `--session`, use that session.
- If the user provides `--deeplink`, extract the session ID from it and use that session.
- If no source is provided, treat the active conversation as the primary source and let the script pick the newest local Codex session whose stored `cwd` matches the project directory.
- If no matching session exists, still generate the handoff docs from project state and note that no session log was found.

## Workflow

1. Determine the project directory. Default to the current working directory unless the user clearly names another path.
2. Run `scripts/thread_handoff.py create` with `--cwd`, plus `--session` or `--deeplink` when supplied.
3. Open `HANDOFF_DOCUMENTS/manifest.json` and the generated Markdown drafts.
4. Use the active Codex model and the visible conversation context to replace draft placeholders with concise, useful handoff content.
5. Keep the exact continuation prompt in `10_NEW_THREAD_PROMPT.md` unless the user asks for a different wording.
6. Do not include raw full session logs. Summarize. Quote only short, necessary excerpts.

## Required Output Files

Generate and polish these files:

- `00_START_HERE.md`: reading order, source session, project path, and what the next thread should do first.
- `01_PROJECT_OVERVIEW.md`: purpose, stack, important directories, package manager, branch, and repository state.
- `02_THREAD_SUMMARY.md`: narrative summary of what happened in the source thread.
- `03_CURRENT_STATE.md`: what works, what is incomplete, current files/branch, and repo cleanliness.
- `04_CHANGED_FILES.md`: changed/created/deleted files and why each matters.
- `05_DECISIONS_AND_CONSTRAINTS.md`: choices made, constraints, preferences, and things not to change.
- `06_COMMANDS_AND_TESTS.md`: commands run, test/build results, dev server URLs, and failures.
- `07_ERRORS_AND_BLOCKERS.md`: unresolved errors, blockers, risks, and missing information.
- `08_NEXT_STEPS.md`: exact recommended next actions for the new thread.
- `09_USER_PREFERENCES.md`: user preferences and collaboration style relevant to continuation.
- `10_NEW_THREAD_PROMPT.md`: ready-to-use prompt for the next thread.
- `CONTEXT_BUNDLE.md`: compact single-file version for upload or paste.
- `manifest.json`: structured facts collected by the script.

For detailed content expectations, see `references/handoff-document-guide.md`.

## Safety Rules

- Redact secrets before writing docs: API keys, auth tokens, `.env` values, passwords, private keys, wallet seed/recovery phrases, SSH keys, and credential-like values.
- Do not read or copy known credential files such as `.env`, `.npmrc`, `.pypirc`, `auth.json`, SSH keys, wallet files, or cloud credential files.
- Do not run project tests, package installs, migrations, formatters, or dev servers unless the user asks. The script may run read-only commands such as `git status`, `git diff --stat`, and `git log -1`.
- Write only inside `HANDOFF_DOCUMENTS/` unless the user explicitly requests another output path.
- If redaction is uncertain, prefer omitting the excerpt and noting that sensitive-looking content was removed.

## New Thread Prompt

`10_NEW_THREAD_PROMPT.md` must include this exact prompt:

```text
I am continuing from another Codex thread. Read HANDOFF_DOCUMENTS/00_START_HERE.md first, then follow the reading order. Use 08_NEXT_STEPS.md as the execution guide. Do not revert prior changes unless I explicitly ask.
```
