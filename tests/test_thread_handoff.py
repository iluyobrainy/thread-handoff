import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "thread-handoff" / "scripts" / "thread_handoff.py"
SPEC = importlib.util.spec_from_file_location("thread_handoff", SCRIPT)
thread_handoff = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(thread_handoff)


class ThreadHandoffTests(unittest.TestCase):
    def test_extract_session_id_from_deeplink(self):
        deeplink = "codex://thread/019e2360-3c4f-7e63-a651-7d0833346b9c?x=1"
        self.assertEqual(
            thread_handoff.extract_session_id(deeplink),
            "019e2360-3c4f-7e63-a651-7d0833346b9c",
        )

    def test_redactor_masks_common_secrets(self):
        redactor = thread_handoff.Redactor()
        text = "\n".join(
            [
                "OPENAI_API_KEY=sk-abcdefghijklmnopqrstuvwxyz",
                "Authorization: Bearer abcdefghijklmnop",
                "seed phrase: abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon abandon about",
            ]
        )
        redacted = redactor.redact_text(text)
        self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", redacted)
        self.assertNotIn("abcdefghijklmnop", redacted)
        self.assertNotIn("abandon abandon", redacted)
        self.assertGreaterEqual(redactor.count, 3)

    def test_create_docs_for_non_git_project(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "project"
            project.mkdir()
            (project / "package.json").write_text('{"name":"demo"}', encoding="utf-8")

            codex_home = root / ".codex"
            session_dir = codex_home / "sessions" / "2026" / "05" / "12"
            session_dir.mkdir(parents=True)
            session_id = "019e2360-3c4f-7e63-a651-7d0833346b9c"
            session_path = session_dir / f"rollout-2026-05-12T00-00-00-{session_id}.jsonl"
            session_path.write_text(
                "\n".join(
                    [
                        json.dumps(
                            {
                                "timestamp": "2026-05-12T00:00:00Z",
                                "type": "session_meta",
                                "payload": {"id": session_id, "cwd": str(project)},
                            }
                        ),
                        json.dumps(
                            {
                                "timestamp": "2026-05-12T00:01:00Z",
                                "type": "event_msg",
                                "payload": {
                                    "type": "user_message",
                                    "message": "Build a handoff. token=supersecretvalue",
                                },
                            }
                        ),
                    ]
                ),
                encoding="utf-8",
            )

            out = project / "HANDOFF_DOCUMENTS"
            code = thread_handoff.main(
                [
                    "create",
                    "--cwd",
                    str(project),
                    "--codex-home",
                    str(codex_home),
                    "--session",
                    session_id,
                    "--output",
                    str(out),
                ]
            )
            self.assertEqual(code, 0)
            self.assertTrue((out / "00_START_HERE.md").exists())
            manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertFalse(manifest["git"]["is_git_repo"])
            self.assertEqual(manifest["source"]["selected_session"]["id"], session_id)
            self.assertNotIn("supersecretvalue", (out / "manifest.json").read_text(encoding="utf-8"))

    def test_environment_session_must_match_cwd(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "project"
            other = root / "other"
            project.mkdir()
            other.mkdir()
            session_id = "019e2360-3c4f-7e63-a651-7d0833346b9c"
            sessions = [{"id": session_id, "cwd": str(other)}]
            old_value = os.environ.get("CODEX_SESSION_ID")
            os.environ["CODEX_SESSION_ID"] = session_id
            try:
                selected = thread_handoff.select_session(sessions, project, None, None)
            finally:
                if old_value is None:
                    os.environ.pop("CODEX_SESSION_ID", None)
                else:
                    os.environ["CODEX_SESSION_ID"] = old_value
            self.assertIsNone(selected["selected"])


if __name__ == "__main__":
    unittest.main()
