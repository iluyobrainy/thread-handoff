#!/usr/bin/env python3
"""Create local handoff documents for continuing a Codex thread."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "vendor",
    "dist",
    "build",
    ".next",
    ".cache",
    ".turbo",
    "target",
    "__pycache__",
    ".venv",
    "venv",
    "HANDOFF_DOCUMENTS",
}

MANIFEST_NAMES = {
    "package.json",
    "pnpm-lock.yaml",
    "package-lock.json",
    "yarn.lock",
    "bun.lockb",
    "pyproject.toml",
    "requirements.txt",
    "uv.lock",
    "poetry.lock",
    "Cargo.toml",
    "go.mod",
    "composer.json",
    "Gemfile",
    "deno.json",
    "next.config.js",
    "next.config.ts",
    "vite.config.js",
    "vite.config.ts",
    "tsconfig.json",
}

SENSITIVE_FILE_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "auth.json",
    "credentials",
    "credentials.json",
    "id_rsa",
    "id_ed25519",
}


class Redactor:
    def __init__(self) -> None:
        self.count = 0

    def _replace(self, pattern: re.Pattern[str], repl: str, text: str) -> str:
        def inner(match: re.Match[str]) -> str:
            self.count += 1
            return match.expand(repl)

        return pattern.sub(inner, text)

    def redact(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, list):
            return [self.redact(item) for item in value]
        if isinstance(value, dict):
            return {key: self.redact(item) for key, item in value.items()}
        return value

    def redact_text(self, text: str) -> str:
        if not text:
            return text

        patterns: list[tuple[re.Pattern[str], str]] = [
            (
                re.compile(
                    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----",
                    re.MULTILINE,
                ),
                "[REDACTED PRIVATE KEY BLOCK]",
            ),
            (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED OPENAI KEY]"),
            (re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"), "[REDACTED GITHUB TOKEN]"),
            (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED AWS ACCESS KEY]"),
            (
                re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{12,}"),
                "Bearer [REDACTED TOKEN]",
            ),
            (
                re.compile(
                    r"(?im)^(\s*(?:api[_-]?key|access[_-]?token|auth[_-]?token|token|password|passwd|secret|client_secret|private[_-]?key)\s*[:=]\s*)([\"']?)[^\s\"',;]+([\"']?)"
                ),
                r"\1\2[REDACTED]\3",
            ),
            (
                re.compile(
                    r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|token|password|passwd|secret|client_secret|private[_-]?key)(\s*[:=]\s*)([\"']?)[^\s\"',;]+([\"']?)"
                ),
                r"\1\2\3[REDACTED]\4",
            ),
            (
                re.compile(
                    r"(?i)\b(seed phrase|recovery phrase|mnemonic)(.{0,30})([a-z]+(?:\s+[a-z]+){11,23})"
                ),
                r"\1\2[REDACTED RECOVERY PHRASE]",
            ),
        ]

        redacted = text
        for pattern, repl in patterns:
            redacted = self._replace(pattern, repl, redacted)
        return redacted


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def norm_path(path: str | Path) -> str:
    return str(Path(path).expanduser().resolve()).casefold()


def run_command(args: list[str], cwd: Path, timeout: int = 20) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return {"ok": False, "exit_code": None, "stdout": "", "stderr": f"{args[0]} not found"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "exit_code": None, "stdout": "", "stderr": "command timed out"}

    return {
        "ok": proc.returncode == 0,
        "exit_code": proc.returncode,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }


def truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 80)].rstrip() + "\n[TRUNCATED]"


def extract_session_id(text: str | None) -> str | None:
    if not text:
        return None
    match = UUID_RE.search(text)
    return match.group(0).lower() if match else None


def codex_home_from_env(value: str | None = None) -> Path:
    if value:
        return Path(value).expanduser()
    env_home = os.environ.get("CODEX_HOME")
    if env_home:
        return Path(env_home).expanduser()
    return Path.home() / ".codex"


def session_files(codex_home: Path) -> list[Path]:
    roots = [codex_home / "sessions", codex_home / "archived_sessions"]
    files: list[Path] = []
    for root in roots:
        if root.exists():
            files.extend(root.rglob("*.jsonl"))
    return sorted(files, key=lambda path: path.stat().st_mtime, reverse=True)


def read_session_index(codex_home: Path) -> dict[str, dict[str, Any]]:
    index_path = codex_home / "session_index.jsonl"
    records: dict[str, dict[str, Any]] = {}
    if not index_path.exists():
        return records
    for line in index_path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        session_id = str(item.get("id", "")).lower()
        if session_id:
            records[session_id] = item
    return records


def read_session_meta(path: Path, index: dict[str, dict[str, Any]]) -> dict[str, Any]:
    session_id = extract_session_id(path.name)
    meta: dict[str, Any] = {
        "id": session_id,
        "path": str(path),
        "cwd": None,
        "timestamp": None,
        "updated_at": dt.datetime.fromtimestamp(path.stat().st_mtime, dt.timezone.utc).isoformat(
            timespec="seconds"
        ),
        "thread_name": None,
    }
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line_number, line in enumerate(handle):
                if line_number > 250:
                    break
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                payload = item.get("payload", {})
                if item.get("type") == "session_meta":
                    meta["id"] = str(payload.get("id") or meta["id"] or "").lower() or None
                    meta["cwd"] = payload.get("cwd") or meta["cwd"]
                    meta["timestamp"] = payload.get("timestamp") or item.get("timestamp")
                elif item.get("type") == "turn_context":
                    meta["cwd"] = payload.get("cwd") or meta["cwd"]
                if meta.get("id") and meta.get("cwd"):
                    break
    except OSError:
        pass

    if meta.get("id") in index:
        indexed = index[str(meta["id"])]
        meta["thread_name"] = indexed.get("thread_name")
        meta["updated_at"] = indexed.get("updated_at") or meta["updated_at"]
    return meta


def discover_sessions(codex_home: Path) -> list[dict[str, Any]]:
    index = read_session_index(codex_home)
    return [read_session_meta(path, index) for path in session_files(codex_home)]


def select_session(
    sessions: list[dict[str, Any]], cwd: Path, session_id: str | None, deeplink: str | None
) -> dict[str, Any]:
    explicit_id = session_id or extract_session_id(deeplink)
    env_id = (
        os.environ.get("CODEX_SESSION_ID")
        or os.environ.get("CODEX_THREAD_ID")
        or os.environ.get("SESSION_ID")
    )
    env_id = extract_session_id(env_id)
    cwd_norm = norm_path(cwd)

    if explicit_id:
        for session in sessions:
            if str(session.get("id", "")).lower() == explicit_id.lower():
                return {"mode": "explicit", "selected": session, "candidates": []}
        return {
            "mode": "explicit",
            "selected": None,
            "candidates": [],
            "warning": f"No local Codex session log found for {explicit_id}.",
        }

    if env_id:
        for session in sessions:
            session_cwd = session.get("cwd")
            if (
                str(session.get("id", "")).lower() == env_id.lower()
                and session_cwd
                and norm_path(session_cwd) == cwd_norm
            ):
                return {"mode": "environment", "selected": session, "candidates": []}

    matching = [session for session in sessions if session.get("cwd") and norm_path(session["cwd"]) == cwd_norm]
    selected = matching[0] if matching else None
    return {"mode": "latest_matching_cwd", "selected": selected, "candidates": matching[:8]}


def collect_git_state(cwd: Path, redactor: Redactor) -> dict[str, Any]:
    inside = run_command(["git", "rev-parse", "--is-inside-work-tree"], cwd)
    if not inside["ok"]:
        return {"is_git_repo": False, "note": "No git repo detected for this directory."}

    root = run_command(["git", "rev-parse", "--show-toplevel"], cwd)
    root_path = Path(root["stdout"]) if root["ok"] and root["stdout"] else cwd
    data = {
        "is_git_repo": True,
        "root": redactor.redact_text(str(root_path)),
        "branch": run_command(["git", "branch", "--show-current"], cwd)["stdout"],
        "head": run_command(["git", "log", "-1", "--oneline"], cwd)["stdout"],
        "status_short": run_command(["git", "status", "--short"], cwd)["stdout"],
        "diff_stat": run_command(["git", "diff", "--stat"], cwd)["stdout"],
        "diff_name_status": run_command(["git", "diff", "--name-status"], cwd)["stdout"],
        "staged_diff_stat": run_command(["git", "diff", "--cached", "--stat"], cwd)["stdout"],
        "remotes": run_command(["git", "remote", "-v"], cwd)["stdout"],
    }
    return redactor.redact(data)


def discover_project(cwd: Path, redactor: Redactor) -> dict[str, Any]:
    files: list[str] = []
    manifests: list[str] = []
    sensitive_skipped: list[str] = []

    for root, dirs, names in os.walk(cwd):
        rel_root = Path(root).relative_to(cwd)
        dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
        depth = 0 if str(rel_root) == "." else len(rel_root.parts)
        if depth > 4:
            dirs[:] = []
            continue

        for name in names:
            rel = Path(root, name).relative_to(cwd).as_posix()
            if name in SENSITIVE_FILE_NAMES or name.startswith(".env."):
                sensitive_skipped.append(rel)
                continue
            files.append(rel)
            if name in MANIFEST_NAMES:
                manifests.append(rel)
            if len(files) >= 400:
                break
        if len(files) >= 400:
            break

    return redactor.redact(
        {
            "cwd": str(cwd),
            "manifests": sorted(manifests),
            "files_sample": sorted(files)[:250],
            "sensitive_files_skipped": sorted(sensitive_skipped),
        }
    )


def text_from_message_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for item in content:
        if not isinstance(item, dict):
            continue
        text = item.get("text")
        if isinstance(text, str):
            parts.append(text)
    return "\n".join(parts)


def extract_session_details(
    session: dict[str, Any] | None, redactor: Redactor, max_messages: int, max_chars: int
) -> dict[str, Any]:
    if not session or not session.get("path"):
        return {"messages": [], "commands": [], "note": "No session log selected."}

    path = Path(session["path"])
    messages: list[dict[str, Any]] = []
    commands_by_call: dict[str, dict[str, Any]] = {}
    ordered_call_ids: list[str] = []

    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"messages": [], "commands": [], "note": f"Could not read session log: {exc}"}

    with handle:
        for line in handle:
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue

            item_type = item.get("type")
            payload = item.get("payload", {})
            timestamp = item.get("timestamp")

            if item_type == "event_msg":
                event_type = payload.get("type")
                if event_type == "user_message":
                    messages.append(
                        {
                            "timestamp": timestamp,
                            "role": "user",
                            "text": truncate(str(payload.get("message", "")), max_chars),
                        }
                    )
                elif event_type == "agent_message":
                    messages.append(
                        {
                            "timestamp": timestamp,
                            "role": "assistant",
                            "text": truncate(str(payload.get("message", "")), max_chars),
                        }
                    )
                continue

            if item_type != "response_item":
                continue

            payload_type = payload.get("type")
            if payload_type == "message":
                role = payload.get("role")
                if role in {"user", "assistant"}:
                    text = text_from_message_content(payload.get("content"))
                    if text:
                        messages.append(
                            {
                                "timestamp": timestamp,
                                "role": role,
                                "text": truncate(text, max_chars),
                            }
                        )
            elif payload_type == "function_call":
                call_id = payload.get("call_id")
                name = payload.get("name")
                if call_id and name:
                    entry = {
                        "timestamp": timestamp,
                        "tool": name,
                        "arguments": truncate(str(payload.get("arguments", "")), max_chars),
                        "output_excerpt": "",
                        "exit_code": None,
                    }
                    commands_by_call[call_id] = entry
                    ordered_call_ids.append(call_id)
            elif payload_type == "function_call_output":
                call_id = payload.get("call_id")
                if call_id in commands_by_call:
                    output = str(payload.get("output", ""))
                    exit_match = re.search(r"Exit code:\s*(-?\d+)", output)
                    commands_by_call[call_id]["exit_code"] = (
                        int(exit_match.group(1)) if exit_match else None
                    )
                    commands_by_call[call_id]["output_excerpt"] = truncate(output, max_chars)

    deduped: list[dict[str, Any]] = []
    for message in messages:
        if deduped and deduped[-1]["role"] == message["role"] and deduped[-1]["text"] == message["text"]:
            continue
        deduped.append(message)

    commands = [commands_by_call[call_id] for call_id in ordered_call_ids if call_id in commands_by_call]
    return redactor.redact(
        {
            "messages": deduped[-max_messages:],
            "commands": commands[-80:],
            "message_count_in_excerpt": min(len(deduped), max_messages),
            "command_count_in_excerpt": min(len(commands), 80),
        }
    )


def markdown_list(items: list[str], empty: str = "None found.") -> str:
    if not items:
        return f"- {empty}"
    return "\n".join(f"- `{item}`" for item in items)


def write_file(path: Path, content: str) -> None:
    path.write_text(content.rstrip() + "\n", encoding="utf-8")


def create_docs(out_dir: Path, manifest: dict[str, Any]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    project = manifest["project"]
    git = manifest["git"]
    session = manifest["source"].get("selected_session")
    session_details = manifest["session_details"]
    messages = session_details.get("messages", [])
    commands = session_details.get("commands", [])

    selected_label = "No local session selected."
    if session:
        selected_label = f"{session.get('id')} ({session.get('thread_name') or 'untitled'})"

    docs: dict[str, str] = {}
    docs["00_START_HERE.md"] = f"""# Start Here

Generated: {manifest["generated_at"]}

Project directory: `{project["cwd"]}`

Source session: {selected_label}

Read these files in order:

1. `01_PROJECT_OVERVIEW.md`
2. `02_THREAD_SUMMARY.md`
3. `03_CURRENT_STATE.md`
4. `04_CHANGED_FILES.md`
5. `05_DECISIONS_AND_CONSTRAINTS.md`
6. `06_COMMANDS_AND_TESTS.md`
7. `07_ERRORS_AND_BLOCKERS.md`
8. `08_NEXT_STEPS.md`
9. `09_USER_PREFERENCES.md`
10. `10_NEW_THREAD_PROMPT.md`

This package was generated by `thread-handoff`. The Markdown files are drafts until the active Codex model polishes them with conversation context.
"""

    docs["01_PROJECT_OVERVIEW.md"] = f"""# Project Overview

Project directory: `{project["cwd"]}`

Git repo detected: `{git.get("is_git_repo")}`

Branch: `{git.get("branch", "unknown") or "unknown"}`

HEAD: `{git.get("head", "unknown") or "unknown"}`

Important manifests:

{markdown_list(project.get("manifests", []), "No common manifests found.")}

Sample files:

{markdown_list(project.get("files_sample", [])[:80], "No files found.")}

Sensitive files skipped:

{markdown_list(project.get("sensitive_files_skipped", []), "No known sensitive files encountered.")}
"""

    excerpt_lines = []
    for item in messages[-12:]:
        text = str(item.get("text", "")).replace("\n", " ")
        excerpt_lines.append(f"- **{item.get('role')}**: {truncate(text, 500)}")
    docs["02_THREAD_SUMMARY.md"] = f"""# Thread Summary

Draft from selected session excerpts. Replace this section with a concise narrative summary before final handoff.

Source session: {selected_label}

Recent conversation excerpts:

{chr(10).join(excerpt_lines) if excerpt_lines else "- No conversation excerpts available."}
"""

    status = git.get("status_short") or "Working tree appears clean, or git status was unavailable."
    docs["03_CURRENT_STATE.md"] = f"""# Current State

Git state:

```text
{status}
```

Diff stat:

```text
{git.get("diff_stat") or "No unstaged diff stat available."}
```

Staged diff stat:

```text
{git.get("staged_diff_stat") or "No staged diff stat available."}
```

Notes to refine:

- Summarize what works now.
- Summarize what is incomplete.
- Mention any dev server, build, or test status known from this thread.
"""

    docs["04_CHANGED_FILES.md"] = f"""# Changed Files

Git name-status:

```text
{git.get("diff_name_status") or "No changed file name-status available."}
```

Git status:

```text
{status}
```

For final handoff, explain why each changed file matters.
"""

    docs["05_DECISIONS_AND_CONSTRAINTS.md"] = """# Decisions And Constraints

Capture:

- Important user decisions from the source thread.
- Architecture, product, UX, safety, or workflow constraints.
- Any approaches that were rejected.
- Files or behavior the next thread should avoid changing.

Draft note: the script cannot infer all decisions. The active Codex model should fill this from the visible thread and session excerpts.
"""

    command_lines = []
    for command in commands[-30:]:
        command_lines.append(
            "\n".join(
                [
                    f"## {command.get('tool')} at {command.get('timestamp')}",
                    "",
                    "Arguments:",
                    "",
                    "```text",
                    str(command.get("arguments") or ""),
                    "```",
                    "",
                    f"Exit code: `{command.get('exit_code')}`",
                    "",
                    "Output excerpt:",
                    "",
                    "```text",
                    str(command.get("output_excerpt") or ""),
                    "```",
                ]
            )
        )
    docs["06_COMMANDS_AND_TESTS.md"] = f"""# Commands And Tests

{chr(10).join(command_lines) if command_lines else "No command excerpts available."}

For final handoff, add a short verdict: passed, failed, not run, or blocked.
"""

    failed = [
        command
        for command in commands
        if command.get("exit_code") not in (None, 0)
    ]
    failure_lines = [
        f"- `{command.get('tool')}` at {command.get('timestamp')} exited `{command.get('exit_code')}`"
        for command in failed[-20:]
    ]
    docs["07_ERRORS_AND_BLOCKERS.md"] = f"""# Errors And Blockers

Detected non-zero command exits:

{chr(10).join(failure_lines) if failure_lines else "- None detected in collected command excerpts."}

Add unresolved product, code, dependency, auth, GitHub, or environment blockers here.
"""

    docs["08_NEXT_STEPS.md"] = """# Next Steps

Replace this draft with exact next actions for the new thread.

Suggested structure:

1. Read `00_START_HERE.md` and `manifest.json`.
2. Confirm the current git state.
3. Continue the highest-priority unfinished task from the source thread.
4. Run the relevant validation commands before shipping.
"""

    docs["09_USER_PREFERENCES.md"] = """# User Preferences

Capture user preferences relevant to continuation:

- Communication style.
- Planning versus implementation preference.
- Design, testing, safety, or repository constraints.
- Any explicit phrases like "do not", "always", or "prefer".

Omit preferences that are not relevant to this project.
"""

    standard_prompt = (
        "I am continuing from another Codex thread. Read HANDOFF_DOCUMENTS/00_START_HERE.md "
        "first, then follow the reading order. Use 08_NEXT_STEPS.md as the execution guide. "
        "Do not revert prior changes unless I explicitly ask."
    )
    docs["10_NEW_THREAD_PROMPT.md"] = f"""# New Thread Prompt

```text
{standard_prompt}
```

Project directory: `{project["cwd"]}`
"""

    bundle_sections = []
    for name in [
        "00_START_HERE.md",
        "01_PROJECT_OVERVIEW.md",
        "02_THREAD_SUMMARY.md",
        "03_CURRENT_STATE.md",
        "04_CHANGED_FILES.md",
        "05_DECISIONS_AND_CONSTRAINTS.md",
        "06_COMMANDS_AND_TESTS.md",
        "07_ERRORS_AND_BLOCKERS.md",
        "08_NEXT_STEPS.md",
        "09_USER_PREFERENCES.md",
        "10_NEW_THREAD_PROMPT.md",
    ]:
        bundle_sections.append(f"<!-- {name} -->\n\n{docs[name]}")
    docs["CONTEXT_BUNDLE.md"] = "# Context Bundle\n\n" + "\n\n---\n\n".join(bundle_sections)

    for name, content in docs.items():
        write_file(out_dir / name, content)

    write_file(out_dir / "manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))


def build_manifest(args: argparse.Namespace) -> dict[str, Any]:
    redactor = Redactor()
    cwd = Path(args.cwd).expanduser().resolve()
    codex_home = codex_home_from_env(args.codex_home).resolve()
    sessions = discover_sessions(codex_home)
    selected = select_session(sessions, cwd, args.session, args.deeplink)
    session_details = extract_session_details(
        selected.get("selected"), redactor, args.max_messages, args.max_message_chars
    )

    manifest = {
        "generated_at": utc_now(),
        "tool": "thread-handoff",
        "project": discover_project(cwd, redactor),
        "git": collect_git_state(cwd, redactor),
        "source": {
            "mode": selected.get("mode"),
            "selected_session": selected.get("selected"),
            "candidate_sessions": selected.get("candidates", []),
            "warning": selected.get("warning"),
            "codex_home": str(codex_home),
        },
        "session_details": session_details,
        "redactions_applied": redactor.count,
    }
    return redactor.redact(manifest)


def create(args: argparse.Namespace) -> int:
    cwd = Path(args.cwd).expanduser().resolve()
    output = Path(args.output).expanduser().resolve() if args.output else cwd / "HANDOFF_DOCUMENTS"
    manifest = build_manifest(args)
    create_docs(output, manifest)
    print(f"Created handoff documents: {output}")
    print(f"Selected session: {manifest['source'].get('selected_session', {}).get('id') if manifest['source'].get('selected_session') else 'none'}")
    print(f"Redactions applied: {manifest.get('redactions_applied', 0)}")
    return 0


def find(args: argparse.Namespace) -> int:
    cwd = Path(args.cwd).expanduser().resolve()
    codex_home = codex_home_from_env(args.codex_home).resolve()
    sessions = discover_sessions(codex_home)
    selected = select_session(sessions, cwd, args.session, args.deeplink)
    print(json.dumps(selected, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Create Codex thread handoff documents.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument("--cwd", default=os.getcwd(), help="Project directory.")
        subparser.add_argument("--codex-home", default=None, help="Codex home directory.")
        subparser.add_argument("--session", default=None, help="Codex session ID.")
        subparser.add_argument("--deeplink", default=None, help="Codex deeplink containing a session ID.")

    create_parser = subparsers.add_parser("create", help="Create HANDOFF_DOCUMENTS.")
    add_common(create_parser)
    create_parser.add_argument("--output", default=None, help="Output directory.")
    create_parser.add_argument("--max-messages", type=int, default=60)
    create_parser.add_argument("--max-message-chars", type=int, default=4000)
    create_parser.set_defaults(func=create)

    find_parser = subparsers.add_parser("find", help="Find the selected source session.")
    add_common(find_parser)
    find_parser.set_defaults(func=find)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
