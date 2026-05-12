# Handoff Document Guide

Use this guide after `scripts/thread_handoff.py create` generates the draft files.

## Tone

Write for a capable agent that has no prior thread context. Prefer concrete state, commands, paths, decisions, and next actions over a long transcript summary.

## File Expectations

`00_START_HERE.md` should tell the new thread exactly what to read and what source session/project the package came from.

`01_PROJECT_OVERVIEW.md` should identify the repository, app purpose, stack, package manager, important manifests, branch, and top-level layout.

`02_THREAD_SUMMARY.md` should explain the actual work done in the source thread in chronological order. Keep it concise but complete enough to recover intent.

`03_CURRENT_STATE.md` should describe what exists now, what works, what is unfinished, and whether the repo is clean or dirty.

`04_CHANGED_FILES.md` should group changed files by purpose. If the script only has a git status entry, add a short best-effort explanation or mark it as unknown.

`05_DECISIONS_AND_CONSTRAINTS.md` should capture choices, user preferences, rejected approaches, safety constraints, and important "do not change" notes.

`06_COMMANDS_AND_TESTS.md` should list commands run, results, relevant failures, and commands the next thread should rerun before shipping.

`07_ERRORS_AND_BLOCKERS.md` should call out unresolved problems, missing credentials, ambiguous requirements, blocked GitHub actions, or local environment issues.

`08_NEXT_STEPS.md` should be actionable. Each item should be something the next thread can start without rereading the full transcript.

`09_USER_PREFERENCES.md` should include only preferences that affect continuation, such as preferred verbosity, implementation style, or explicit constraints.

`10_NEW_THREAD_PROMPT.md` should keep the standard prompt from `SKILL.md` and may add a short project-specific note below it.

`CONTEXT_BUNDLE.md` should be a compact single-file version. Include enough detail for upload/paste, but keep raw excerpts short.

`manifest.json` is machine-readable support data. Do not manually prettify it unless the user asks.
