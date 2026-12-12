import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest import TestCase

import campaign_deadline as deadline
import drain
import research_control as ctrl


class DeadlineTests(TestCase):
    def test_stop_only_owned_session_and_hold_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            code = "import subprocess,time; subprocess.Popen(['sleep','60']); time.sleep(60)"
            worker = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
            other = subprocess.Popen(["sleep", "60"], start_new_session=True)
            try:
                deadline_at = time.monotonic() + 5
                while time.monotonic() < deadline_at:
                    if len(deadline.process_groups().get(worker.pid, {})) > 1:
                        break
                    time.sleep(.02)
                self.assertGreater(len(deadline.process_groups()[worker.pid]), 1)
                job = dict(id="任务 1", supervised=True, workdir="work", result="work/report.md")
                ctrl.atomic(batch / "work/report.md", b"unfinished")
                ctrl.atomic(batch / "supervised/任务-1/turn-01/events.jsonl", b"")
                queued = dict(id="任务 2", queued=True)
                jobs = [job, queued, dict(id="任务 3", supervised=True)]
                ctrl.save(batch / "supervised/任务-1/owner.json", dict(pid=worker.pid, identity=drain.identity(worker.pid)))
                ctrl.save(batch / "supervised/任务-3/owner.json", dict(pid=other.pid, identity="stale identity"))
                policy = {"stopAt": (datetime.now(ctrl.SHANGHAI) + timedelta(minutes=1)).isoformat()}
                self.assertFalse(deadline.enforce(batch, jobs, policy))
                policy["stopAt"] = (datetime.now(ctrl.SHANGHAI) - timedelta(seconds=1)).isoformat()
                self.assertTrue(deadline.enforce(batch, jobs, policy))
                self.assertTrue(deadline.enforce(batch, jobs, policy))
                note = ctrl.read(batch / "supervised/任务-1/turn-01/handoff-unverified.json")
                self.assertEqual(note["cause"], "batch_deadline")
                self.assertFalse(note["verified"])
                self.assertFalse(ctrl.accepted(batch, job))
                self.assertFalse(queued["queued"])
                self.assertEqual(policy["scienceMode"], "freeze")
                self.assertNotIn(worker.pid, deadline.process_groups())
                self.assertIsNone(other.poll())
            finally:
                for p in (worker, other):
                    if p.poll() is None:
                        p.terminate()
                    p.wait()
