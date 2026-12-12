from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import hourly_brief
import research_control as ctrl
import research_worker


class EfficiencyTests(TestCase):
    def test_all_disposition_paths_are_checked(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "a").write_text("反例")
            (work / "b").write_text("极限")
            data = dict(kind="BLOCKED", reason="缺少实测", evidence=["a", "b"])
            ctrl.save(work / "disposition.json", data)
            self.assertEqual(research_worker.disposition(work), data)
            for invalid in ([], ["a", "missing"], [str(work.parent)], [None]):
                ctrl.save(work / "disposition.json", dict(data, evidence=invalid))
                with self.assertRaises(ValueError):
                    research_worker.disposition(work)

    def test_snapshot_and_idempotent_hourly_delivery(self):
        with TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            root = Path(tmp)
            config = root / "panel.json"
            batch = root / "batch"
            hour = datetime(2026, 12, 3, 23, tzinfo=ctrl.SHANGHAI)
            ctrl.save(config, dict(projects=[dict(adapter="codex_cli", root="batch",
                      folders={"待发给 Gemini": "research/out"})], researchQuestions={"inbox": "inbox"}))
            ctrl.save(batch / "research-policy.json", {"scienceMode": "freeze"})
            ctrl.save(batch / "task-status.json", {"tasks": []})
            ctrl.atomic(batch / "hourly-snapshots/20261203-23/任务 1.md", b"snapshot")
            first = hourly_brief.brief(config, hour)
            self.assertEqual(first["missingReports"], ["任务 1"])
            self.assertFalse(first["currentExchange"])
            data = dict(report="小时原件", prompt="拓展")
            receipt = hourly_brief.prepare(config, hour, data)
            record = ctrl.read(Path(receipt["receipt"]))
            self.assertEqual(ctrl.digest(Path(receipt["prompt"])), record["prompt_sha256"])
            self.assertEqual(ctrl.digest(root / "ai/OLED-主控小时报告-20261203-230000.md"), record["source_sha256"])
            self.assertTrue(hourly_brief.prepare(config, hour, data)["existing"])
            with self.assertRaises(ValueError):
                hourly_brief.prepare(config, hour, dict(data, prompt="另一个输入"))
            self.assertEqual(hourly_brief.brief(config, hour)["currentExchange"][0]["status"], "prepared")
