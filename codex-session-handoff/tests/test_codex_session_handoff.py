from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "codex_session_handoff.py"
PROJECT_PATH = "/tmp/codex-session-handoff-project"


def write_meta(handle, *, session_id: str, cwd: str, started: str) -> None:
    handle.write(
        json.dumps(
            {
                "timestamp": started,
                "type": "session_meta",
                "payload": {
                    "id": session_id,
                    "timestamp": started,
                    "cwd": cwd,
                    "originator": "codex-tui",
                    "cli_version": "0.0.0-test",
                },
            }
        )
        + "\n"
    )


def write_message(handle, *, role: str, timestamp: str, text: str, phase: str | None = None) -> None:
    content_type = "output_text" if role == "assistant" else "input_text"
    payload = {
        "type": "message",
        "role": role,
        "content": [{"type": content_type, "text": text}],
    }
    if phase:
        payload["phase"] = phase
    handle.write(
        json.dumps(
            {
                "timestamp": timestamp,
                "type": "response_item",
                "payload": payload,
            }
        )
        + "\n"
    )


def write_event(handle, *, timestamp: str, event_type: str) -> None:
    handle.write(
        json.dumps(
            {
                "timestamp": timestamp,
                "type": "event_msg",
                "payload": {"type": event_type},
            }
        )
        + "\n"
    )


def set_mtime(path: Path, mtime_iso: str) -> None:
    dt = datetime.fromisoformat(mtime_iso.replace("Z", "+00:00"))
    os.utime(path, (dt.timestamp(), dt.timestamp()))


class CodexSessionHandoffTests(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="codex-session-handoff-test-")
        self.addCleanup(self.temp_dir.cleanup)

        self.codex_root = Path(self.temp_dir.name) / "codex-sessions"
        old_dir = self.codex_root / "2026" / "03" / "16"
        new_dir = self.codex_root / "2026" / "03" / "17"
        old_dir.mkdir(parents=True)
        new_dir.mkdir(parents=True)

        self.old_session = old_dir / "rollout-2026-03-16T10-00-00-old-session-id.jsonl"
        self.new_session = new_dir / "rollout-2026-03-17T09-00-00-new-session-id.jsonl"

        with self.old_session.open("w", encoding="utf-8") as handle:
            write_meta(
                handle,
                session_id="old-session-id",
                cwd=PROJECT_PATH,
                started="2026-03-16T10:00:00Z",
            )
            write_message(
                handle,
                role="user",
                timestamp="2026-03-16T10:00:01Z",
                text="old ask",
            )
            write_message(
                handle,
                role="assistant",
                timestamp="2026-03-16T10:01:00Z",
                text="old reply",
                phase="final_answer",
            )
        set_mtime(self.old_session, "2026-03-16T15:00:00Z")

        agents_blob = (
            "# AGENTS.md instructions for /tmp/codex-session-handoff-project\n\n"
            "<INSTRUCTIONS>\n"
            + ("filler " * 200)
            + "\n</INSTRUCTIONS>\n"
        )

        with self.new_session.open("w", encoding="utf-8") as handle:
            write_meta(
                handle,
                session_id="new-session-id",
                cwd=PROJECT_PATH,
                started="2026-03-17T09:00:00Z",
            )
            # Injected AGENTS.md blob — should be filtered
            write_message(
                handle,
                role="user",
                timestamp="2026-03-17T09:00:00Z",
                text=agents_blob,
            )
            # Real first user ask
            write_message(
                handle,
                role="user",
                timestamp="2026-03-17T09:00:30Z",
                text="start new work",
            )
            write_message(
                handle,
                role="assistant",
                timestamp="2026-03-17T09:01:00Z",
                text="initial response",
                phase="commentary",
            )
            # Noise: event_msg (should be ignored by parser)
            write_event(
                handle, timestamp="2026-03-17T09:01:30Z", event_type="token_count"
            )
            # Noise: developer role message (should be skipped — parser only keeps user/assistant)
            handle.write(
                json.dumps(
                    {
                        "timestamp": "2026-03-17T09:01:45Z",
                        "type": "response_item",
                        "payload": {
                            "type": "message",
                            "role": "developer",
                            "content": [{"type": "input_text", "text": "dev context"}],
                        },
                    }
                )
                + "\n"
            )
            # Anchor user ask
            write_message(
                handle,
                role="user",
                timestamp="2026-03-17T09:03:00Z",
                text="anchor phrase here please continue",
            )
            write_message(
                handle,
                role="assistant",
                timestamp="2026-03-17T09:04:00Z",
                text="anchored response",
                phase="final_answer",
            )
            # Noise: environment_context auto-stanza — should be filtered
            write_message(
                handle,
                role="user",
                timestamp="2026-03-17T09:04:30Z",
                text="<environment_context>\n  <shell>zsh</shell>\n  <current_date>2026-03-17</current_date>\n</environment_context>",
            )
            # Noise: turn_aborted wrapper — should be filtered
            write_message(
                handle,
                role="user",
                timestamp="2026-03-17T09:04:45Z",
                text="<turn_aborted>\nThe user interrupted the previous turn on purpose. partial stuff.",
            )
            write_message(
                handle,
                role="user",
                timestamp="2026-03-17T09:06:00Z",
                text="final ask",
            )
            write_message(
                handle,
                role="assistant",
                timestamp="2026-03-17T09:07:00Z",
                text="final response",
                phase="final_answer",
            )
        set_mtime(self.new_session, "2026-03-17T15:00:00Z")

    def run_script(self, *args: str) -> str:
        return subprocess.check_output(
            [
                "python3",
                str(SCRIPT_PATH),
                "--codex-root",
                str(self.codex_root),
                *args,
            ],
            text=True,
        )

    def test_prefers_latest_same_repo_session(self) -> None:
        output = self.run_script("--project-path", PROJECT_PATH, "--turns", "3")

        self.assertIn(str(self.new_session), output)
        # Meaningful turns after filtering: start new work, initial response, anchor, anchored, final ask, final response
        self.assertIn("Meaningful turns:    6", output)
        self.assertIn("Recent turns (last 3 of 6)", output)
        self.assertIn("final ask", output)
        self.assertNotIn("old ask", output)
        # Injected noise must be filtered
        self.assertNotIn("AGENTS.md instructions", output)
        self.assertNotIn("environment_context", output)
        self.assertNotIn("turn_aborted", output)
        # Developer role must be filtered
        self.assertNotIn("dev context", output)
        # Phase label should render on final answer
        self.assertIn("[final_answer]", output)

    def test_filters_by_exact_date(self) -> None:
        output = self.run_script(
            "--project-path",
            PROJECT_PATH,
            "--date",
            "2026-03-16",
            "--turns",
            "2",
        )

        self.assertIn(str(self.old_session), output)
        self.assertIn("old ask", output)
        self.assertNotIn(str(self.new_session), output)

    def test_reads_from_anchor_phrase_without_full_transcript(self) -> None:
        output = self.run_script(
            "--project-path",
            PROJECT_PATH,
            "--contains",
            "anchor phrase",
            "--from-match",
        )

        self.assertIn(str(self.new_session), output)
        self.assertIn("Matched turn:", output)
        self.assertIn("Turns from match (4):", output)
        self.assertIn("anchor phrase here please continue", output)
        self.assertIn("final response", output)

        turns_section = output.split("Turns from match (4):", 1)[1]
        self.assertNotIn("start new work", turns_section)

    def test_json_output_shape(self) -> None:
        raw = self.run_script(
            "--project-path",
            PROJECT_PATH,
            "--turns",
            "2",
            "--json",
        )
        payload = json.loads(raw)
        self.assertEqual(payload["session_id"], "new-session-id")
        self.assertEqual(payload["originator"], "codex-tui")
        self.assertEqual(payload["turn_count"], 6)
        self.assertEqual(payload["first_user"], "start new work")
        self.assertEqual(payload["latest_user"], "final ask")
        self.assertEqual(payload["latest_assistant"], "final response")


if __name__ == "__main__":
    unittest.main()
