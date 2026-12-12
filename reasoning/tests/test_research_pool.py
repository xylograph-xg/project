"""Regression cases for the OLED pool. No model calls or live batch mutations."""

import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

import research_control as ctrl
import research_pool as pool
import research_worker as worker


class ResearchPoolTests(TestCase):
    def test_first_deadline(self):
        for minute, second, hour in [(39, 59, 16), (40, 0, 16), (40, 1, 17)]:
            start = datetime(2026, 12, 3, 15, minute, second, tzinfo=ctrl.SHANGHAI)
            self.assertEqual(ctrl.first_due(start.timestamp()).hour, hour)
        late = datetime(2026, 12, 3, 23, 50, tzinfo=ctrl.SHANGHAI)
        self.assertEqual(ctrl.first_due(late.timestamp()).day, 4)

    def test_core_reservations_and_demotion(self):
        with TemporaryDirectory() as tmp:
            batch = Path(tmp)
            core = ["a", "b", "c", "d"]
            jobs = [
                {
                    "id": f"任务 {i}",
                    "researchLine": line,
                    "dispatchApproved": True,
                    "queued": True,
                    "inputs": {},
                    "depends_on": [],
                }
                for i, line in enumerate(["shared1", "shared2", "shared3", "shared4", "a", "b"])
            ]
            jobs.append({"id": "任务 99", "dispatchApproved": True})  # Pre-campaign data.
            policy = {"coreLines": core, "demotedLines": []}
            ctrl.save(batch / "research-policy.json", policy)

            def collect(*args):
                args[1]["queued"] = False

            def run():
                with patch.object(pool, "launch", side_effect=collect) as launch:
                    pool.tick(
                        batch, jobs, "stub", lambda p: "", lambda b, j: None, lambda b, j: False
                    )
                    return [call.args[1]["researchLine"] for call in launch.call_args_list]

            self.assertEqual(run(), ["a", "b", "shared1", "shared2"])
            for job in jobs:
                job["queued"] = True
            policy["demotedLines"] = ["c"]
            ctrl.save(batch / "research-policy.json", policy)
            self.assertEqual(run(), ["a", "b", "shared1", "shared2", "shared3"])

    def test_controller_beats_worker_and_refutation_starts_clean(self):
        with TemporaryDirectory() as tmp:
            batch = Path(tmp)
            work = batch / "work"
            work.mkdir()
            (work / "next-question.md").write_text("worker proposal")
            (work / "result.md").write_text("synthetic result")
            parent = {
                "id": "任务 5",
                "researchLine": "a",
                "session": "original",
                "stage": 1,
                "effort": "high",
                "detail": "sample",
                "workdir": "work",
                "result": "work/result.md",
            }
            ctrl.atomic(ctrl.control_dir(batch, parent) / "direction.md", b"controller decision")
            ctrl.save(ctrl.evidence(batch, parent), {"disposition": {"kind": "REFUTED"}})
            jobs = [parent]
            pool.make_child(batch, jobs, parent, {"coreLines": ["a"]})
            child = jobs[-1]
            self.assertEqual(child["question"], "controller decision")
            self.assertEqual(child["contextMode"], "reset")
            self.assertNotIn("resumeSession", child)
            self.assertFalse((batch / child["dispatch"]).exists())
            self.assertEqual(ctrl.control_dir(batch, parent), ctrl.control_dir(batch, child))

    def test_publish_conflict_keeps_both_files(self):
        with TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "original", Path(tmp) / "copy"
            src.write_bytes(b"v1")
            ctrl.deliver_once(src, dst)
            src.write_bytes(b"v2")
            with self.assertRaises(ValueError):
                ctrl.deliver_once(src, dst)
            self.assertEqual(dst.read_bytes(), b"v1")

    def test_same_directory_correction_and_physics_gate(self):
        with tempfile.TemporaryDirectory() as t:
            b = Path(t).resolve()
            w = b / "work"
            w.mkdir()
            (b / "out").mkdir()
            (w / "verify.py").write_text(
                'import json\nprint("OLED_GATE: "+json.dumps({"dimensions":[{"name":"count","lhs":[0]*7,"rhs":[0]*7}],"limits":[{"name":"zero loss","regime":"k=0","actual":1,"expected":1,"atol":0}]}))'
            )
            j = {
                "id": "任务 01",
                "researchLine": "任务 01",
                "workdir": "work",
                "events": "work/events",
                "dispatch": "work/task",
                "receipt": "work/receipt",
                "result": "out/report.md",
                "verifyPython": sys.executable,
                "dispatchTime": time.time(),
                "effort": "high",
            }
            (w / "task").write_text("科学问题")
            (w / "report.md").write_text("实测测试夹具")
            history = b / "wrapper"
            history.mkdir()
            ctrl.save(history / "spec.json", j)
            direction = ctrl.control_dir(b, j) / "direction.md"
            ctrl.atomic(direction, "主控裁决07".encode())
            fake = b / "fake"
            fake.write_text(
                "#!/usr/bin/env python3\nimport sys,json\nfrom pathlib import Path\nw=Path.cwd(); text=sys.stdin.read(); assert '主控裁决07' in text\nif 'resume' in sys.argv:\n assert sys.argv[-2]=='abcdef12-1234-4567-8abc-1234567890ab'\n assert not (w.parent/'out/report.md').exists()\n (w/'disposition.json').write_text(json.dumps(dict(kind='BLOCKED',reason='缺外部测量',evidence='report.md')))\nPath(sys.argv[sys.argv.index('-o')+1]).write_text('report.md')\nprint(json.dumps(dict(type='thread.started',thread_id='abcdef12-1234-4567-8abc-1234567890ab')))\nprint(json.dumps(dict(type='turn.completed')))\n"
            )
            fake.chmod(0o700)
            worker.run(b, history / "spec.json", str(fake))
            j["session"] = "abcdef12-1234-4567-8abc-1234567890ab"
            assert ctrl.accepted(b, j) and (history / "turn-02").is_dir()
            (w / "verify.py").write_text("changed")
            assert not ctrl.accepted(b, j)
            for field, val in [
                (
                    "limits",
                    [{"name": "bad", "regime": "t=0", "expected": 0, "actual": 1, "atol": 0}],
                ),
                ("dimensions", [{"name": "bad", "lhs": [0] * 7, "rhs": [1] * 7}]),
            ]:
                chk = {
                    "limits": [
                        {"name": "ok", "regime": "t=0", "expected": 0, "actual": 0, "atol": 0}
                    ],
                    "dimensions": [{"name": "ok", "lhs": [0] * 7, "rhs": [0] * 7}],
                }
                chk[field] = val
                try:
                    ctrl.physical_checks("OLED_GATE: " + json.dumps(chk))
                except ValueError:
                    pass
                else:
                    raise AssertionError(field)


if __name__ == "__main__":
    main()
