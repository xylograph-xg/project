import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import interruption
import research_control as ctrl


class RecoveryTests(TestCase):
    def test_thread_prompt_and_turn_must_match(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            uid = "abcdef12-1234-4567-8abc-1234567890ab"
            log = root / "2026/12/03" / f"rollout-{uid}.jsonl"
            events = []
            def add(turn, prompt, amount):
                events.extend([
                    dict(type="event_msg", payload=dict(type="task_started", turn_id=turn)),
                    dict(type="response_item", payload=dict(role="user", content=[{"text":prompt}])),
                    dict(type="token_usage_record", payload=dict(thread_id=uid, turn_id=turn,
                         turn_token_usage={"input_tokens":amount}, thread_token_usage={"input_tokens":999})),
                ])
                ctrl.atomic(log, "\n".join(json.dumps(e) for e in events).encode())
            add("first", "prior", 100)
            add("second", "current", 23)
            self.assertEqual(interruption.observed_usage(uid, "current", root),
                             {"turn_id":"second", "latest_turn_token_usage":{"input_tokens":23}})
            add("third", "current", 1000)
            self.assertIsNone(interruption.observed_usage(uid, "current", root))

    def test_forensic_note_cannot_accept_an_unfinished_turn(self):
        with TemporaryDirectory() as tmp:
            batch = Path(tmp)
            turn = batch / "supervised/任务-1/turn-01"
            job = dict(id="任务 1", workdir="workspace", result="out/r.md")
            ctrl.atomic(batch / "workspace/r.md", b"partial")
            for message, expected in [("429 Too Many Requests", "rate_limited"),
                                      ("You've hit your usage limit", "quota_exhausted")]:
                line = json.dumps(dict(type="turn.failed", error=dict(message=message)))
                ctrl.atomic(turn / "events.jsonl", (line+"\n{").encode())
                note = interruption.snapshot(batch, job, turn, "cli_error", batch/"sessions")
                self.assertEqual(note["cause"], expected)
                self.assertEqual(note["artifacts"]["r.md"], ctrl.digest(batch/"workspace/r.md"))
                self.assertIsNone(note["observed_usage"])
                self.assertFalse(note["verified"])
                self.assertFalse(ctrl.accepted(batch, job))
