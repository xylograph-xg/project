import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from discovery import local
from discovery.physics import TEXT, UNITS, strict_json, verify
from discovery.queue import (
    claim,
    connect,
    dump,
    enqueue,
    finish,
    plan,
    recover,
    run_one,
    worker,
)
from discovery.review import decide, inspect, install, lookup, rollback


def example(key, kind="opposite"):
    return dict(
        result="candidate",
        question=key,
        kind=kind,
        assumptions="pulse-v1",
        definitions=UNITS,
        source_ids=["original"],
        **{k: "人工测试" for k in TEXT},
        example={"E": [2000, 2100, 2200], "k": [1, 5, 2], "n": [1] * 3, "q": [50] * 3, "D": [100] * 3},
    )


class Discovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "pilot"
        self.db = connect(self.home)
        self.addCleanup(self.db.close)
        self.src = {
            "snapshot": "snap",
            "evidence": "sha",
            "sources": [{"record": "original"}],
            "prior": {"finding": []},
            "bridge": "only a model",
        }

    def submit(self, change=None, note=""):
        key = enqueue(self.db, "flat", "sha", note)
        self.assertEqual(claim(self.db, self.src, 0, key)[0], key)
        c = example(key)
        if change:
            c = change(c)
        answer = dump({"content": dump(c), "finish": "stop"})
        self.db.execute("UPDATE jobs SET answer=?,state='received' WHERE id=?", (answer, key))
        finish(self.db, key)
        return key

    def state(self, key):
        return self.db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()[0]

    def decide(self, key, decision="approve", layer="derived"):
        b = inspect(self.db, key, self.src)
        d = {
            "id": key,
            "version": b["version"],
            "digest": b["digest"],
            "decision": decision,
            "layer": layer,
            "independent": "手算",
            "scope": "实例",
            "reason": "fixture",
            "next": "补证",
        }
        decide(self.db, self.home, b, d, self.src, simulation=True)

    def test_calibration_and_rollback(self):
        k = self.submit()
        checks = inspect(self.db, k)["checks"]
        self.assertEqual(checks["exact"], ["-100/3", "75/8"])
        for actual, expect in zip(checks["forward"], [-100 / 3, 75 / 8]):
            self.assertAlmostEqual(actual, expect, delta=0.001)
        self.decide(k)
        self.assertEqual(install(self.db, self.home, k, self.src)["action"], "preview")
        self.assertFalse(lookup(self.home))
        self.assertEqual(install(self.db, self.home, k, self.src, True)["action"], "added")
        self.assertEqual(install(self.db, self.home, k, self.src, True)["action"], "unchanged")
        self.assertEqual(lookup(self.home, "original"), lookup(self.home, "derived-" + k))
        rollback(self.db, k, True)
        self.assertFalse(lookup(self.home))
        self.assertFalse(self.db.execute("SELECT * FROM graph.edges").fetchall())
        with self.assertRaises(ValueError):
            install(self.db, self.home, k, self.src, True)

    def test_untrusted_and_unknown(self):
        for i, change in enumerate(
            (
                {"source_ids": []},
                {"source_ids": ["bad"]},
                {"approve": True},
                {"definitions": {}},
                {"example": {"E": "__import__('os')"}},
            )
        ):
            self.assertEqual(
                self.state(self.submit(lambda c, change=change: dict(c, **change), str(i))), "invalid"
            )
        with self.assertRaises(ValueError):
            strict_json('{"a":1,"a":2}')
        k = self.submit(lambda c: dict(c, kind="other"), "other")
        with self.assertRaises(ValueError):
            self.decide(k)
        self.decide(k, layer="open")
        self.assertEqual(
            install(self.db, self.home, k, self.src)["record"]["statement"]["status"], "open_question"
        )

    def test_false_universal_and_material(self):
        t = dict(self.src, id="t", branch="flat")
        c = example("t", "never_opposite")
        c["example"]["k"] = [1, 2, 3]
        r = verify(c, t)
        self.assertEqual(r["status"], "refuted")
        self.assertGreater(r["trials"], 1)
        for kind in ("material", "not_opposite"):
            k = self.submit(lambda c, kind=kind: dict(c, kind=kind), kind)
            with self.assertRaises(ValueError):
                self.decide(k)
            self.decide(k, "reject", "none")
            self.assertEqual(self.state(k), "reject")

    def test_two_state_proof(self):
        c = example("t", "never_opposite")
        c["example"] = {k: v[:2] for k, v in c["example"].items()}
        self.assertEqual(verify(c, dict(self.src, id="t", branch="two"))["status"], "proved")

    def test_none_and_duplicate(self):
        k = self.submit(lambda c: {"result": "none", "reason": "无新条件"})
        self.assertEqual(self.state(k), "none")
        a = self.submit(note="a")
        b = self.submit(lambda c: dict(c, example=dict(c["example"], E=[100, 200, 300])), "b")
        self.assertEqual(self.state(b), "duplicate")
        self.decide(a, "revise", "none")
        self.assertEqual(
            self.db.execute("SELECT revision FROM jobs WHERE parent=? AND branch='flat'", (a,)).fetchone()[
                0
            ],
            2,
        )

    def test_forgery_expiry_and_tamper(self):
        k = self.submit()
        with self.assertRaises(ValueError):
            install(self.db, self.home, k, self.src, True)
        self.decide(k)
        with self.assertRaises(ValueError):
            install(self.db, self.home, k, dict(self.src, sources=[]), True)
        self.db.execute("UPDATE trusted.reviews SET mac='fake'")
        with self.assertRaises(ValueError):
            install(self.db, self.home, k, self.src, True)
        self.db.execute("UPDATE candidates SET checks='{}'")
        with self.assertRaises(ValueError):
            inspect(self.db, k)
        self.assertFalse(lookup(self.home))

    def test_input_change_and_cooldown(self):
        k = self.submit()
        plan(self.db, dict(self.src, evidence="new"))
        self.assertEqual(self.state(k), "expired")
        plan(self.db, dict(self.src, evidence="new"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM jobs WHERE state='queued'").fetchone()[0], 5)
        self.db.execute("UPDATE control SET paused=1")
        self.assertIsNone(claim(self.db, self.src, 1))

    def test_crash_backoff_and_lock(self):
        with worker(self.home), self.assertRaises(BlockingIOError), worker(self.home):
            pass
        with (
            patch("discovery.queue.freeze", return_value=self.src),
            patch.object(local, "check", side_effect=local.Offline),
        ):
            k = run_one(self.db, self.home, 1)
            self.assertEqual(self.state(k), "queued")
            self.assertIsNone(claim(self.db, self.src, 0))
        self.db.execute("UPDATE jobs SET state='leased' WHERE id=?", (k,))
        recover(self.db)
        self.assertEqual(self.state(k), "queued")
        self.db.execute("UPDATE jobs SET state='sending' WHERE id=?", (k,))
        recover(self.db)
        self.assertEqual(self.state(k), "uncertain")

    def test_rollback_preserves_other_changes(self):
        k = self.submit()
        self.decide(k)
        install(self.db, self.home, k, self.src, True)
        self.db.execute("UPDATE graph.nodes SET record='{}'")
        with self.assertRaises(ValueError):
            rollback(self.db, k, True)
        self.assertEqual(self.state(k), "imported")

    def test_real_review_adapter_with_stubbed_cli(self):
        from unittest.mock import Mock

        from discovery.review import review

        home = self.home.parent / "live"
        home.mkdir()
        key = self.submit()

        def fake(args, **kwargs):
            self.assertEqual(args[args.index("--model") + 1], "gpt-6.2-astra")
            self.assertIn('model_reasoning_effort="high"', args)
            self.assertIn("read-only", args)
            self.assertIn("--output-schema", args)
            self.assertNotIn("OMLX_API_KEY", kwargs["env"])
            bundle = inspect(self.db, key)
            answer = {
                "id": key,
                "version": 1,
                "digest": bundle["digest"],
                "decision": "approve",
                "layer": "derived",
                "independent": "矩检验",
                "scope": "仅实例",
                "reason": "测试",
                "next": "测响应",
            }
            Path(args[args.index("-o") + 1]).write_text(json.dumps(answer))
            return Mock(returncode=0)

        with (
            patch("discovery.review.freeze", return_value=self.src),
            patch("subprocess.run", side_effect=fake),
        ):
            with self.assertRaises(ValueError):
                review(self.db, home, key, {})
            receipt = review(self.db, home, key)
        self.assertEqual(receipt["reviewer"], "codex-exec")
        self.assertEqual(install(self.db, home, key, self.src)["action"], "preview")
        self.assertFalse(lookup(home))

    def test_response_child_and_received_recovery(self):
        k = self.submit()
        child = self.db.execute(
            "SELECT id FROM jobs WHERE branch='response' AND parent=?", (k,)
        ).fetchone()[0]
        claim(self.db, self.src, 0, child)
        c = example(child)
        c["example"]["D"] = [50, 60, 70]
        c["example"]["k"] = [2, 3, 4]
        self.db.execute(
            "UPDATE jobs SET state='received',answer=? WHERE id=?",
            (dump({"content": dump(c), "finish": "stop"}), child),
        )
        recover(self.db)
        self.assertEqual(self.state(child), "invalid")

    def test_report_including_zero_day(self):
        from discovery.queue import today
        from discovery.report import report

        self.submit(lambda c: {"result": "none", "reason": "无增量"})
        dest = self.home / "delivery"
        with patch.object(Path, "home", return_value=dest):
            self.assertEqual(report(self.db, self.home, today(), True)["events"]["none"], 1)
            result = report(self.db, self.home, "2000-01-01", True)
            self.assertEqual(result["events"], {})
            self.assertEqual(
                (dest / "ai" / Path(result["file"]).name).read_bytes(),
                (self.home / result["file"]).read_bytes(),
            )

    def test_new_calibration_rehearsal(self):
        from discovery import calibration

        with (
            patch.object(calibration, "ROOT", self.home.parent),
            patch.object(calibration, "freeze", return_value=self.src),
            patch("discovery.review.freeze", return_value=self.src),
        ):
            result = calibration.run()
        self.assertIn("rollback 0/0", result["graph"])
        self.assertEqual(result["material"]["checks"]["status"], "unsupported")

    def test_limit_and_pilot_budget(self):
        from discovery.queue import event

        for i in range(20):
            k = enqueue(self.db, "flat", "sha", str(i))
            self.db.execute("UPDATE jobs SET state='review' WHERE id=?", (k,))
        enqueue(self.db, "two", "sha")
        self.assertIsNone(claim(self.db, self.src, 0))
        for i in range(10):
            event(self.db, str(i), "sent")
        with patch("discovery.queue.freeze") as read:
            self.assertIsNone(run_one(self.db, self.home, 1))
            read.assert_not_called()

    def test_timeout_never_resubmitted(self):
        with (
            patch("discovery.queue.freeze", return_value=self.src),
            patch.object(local, "check"),
            patch.object(local, "complete", side_effect=TimeoutError) as call,
        ):
            k = run_one(self.db, self.home, 1)
            recover(self.db)
            self.assertEqual(self.state(k), "uncertain")
            self.assertIsNone(claim(self.db, self.src, 0, k))
            call.assert_called_once()

    def test_signed_approval_cannot_follow_changed_candidate(self):
        k = self.submit()
        self.decide(k)
        self.db.execute("UPDATE candidates SET hash='changed' WHERE id=?", (k,))
        with self.assertRaises(ValueError):
            install(self.db, self.home, k, self.src, True)
        self.assertFalse(lookup(self.home))

    def test_structured_cli_failures_leave_unconfirmed_send(self):
        import subprocess
        from discovery import review, cycle

        home = self.home.parent / "live"
        home.mkdir()
        key = self.submit()

        def invalid(args, **kwargs):
            Path(args[args.index("-o") + 1]).write_bytes(b'not-json')

        for failure, diagnostic in (
            (subprocess.CalledProcessError(7, "codex", stderr=b"secret"), "exit=7"),
            (subprocess.TimeoutExpired("codex", 600, stderr=b"secret"), "timeout"),
            (invalid, "output="),
        ):
            with self.subTest(diagnostic), patch.object(review, "freeze", return_value=self.src), patch(
                "subprocess.run", side_effect=failure
            ) as run:
                with self.assertRaisesRegex(review.CloudFailure, diagnostic):
                    review.review(self.db, home, key)
                with self.assertRaisesRegex(ValueError, "不明"):
                    review.review(self.db, home, key)
                run.assert_called_once()
                self.assertEqual(cycle.summarize(self.db)["unconfirmed_reviews"], [key])
                entry = self.db.execute("SELECT detail FROM events WHERE event='codex_unconfirmed' "
                                        "ORDER BY rowid DESC LIMIT 1").fetchone()[0]
                self.assertNotIn("secret", entry)
                self.assertIn(diagnostic, entry)
                cycle.event(self.db, key, "codex_cleared", "reset isolated fixture")

    def test_finish_rechecks_changed_answer_after_unlocked_matching(self):
        from discovery import queue

        def race(db, candidate, **kwargs):
            self.assertFalse(db.in_transaction)
            db.execute("UPDATE jobs SET answer='changed' WHERE state='received'")
            return []
        with patch.object(queue, "similar", race), self.assertRaisesRegex(ValueError, "归属冲突"):
            self.submit()
        self.assertFalse(self.db.execute("SELECT 1 FROM candidates").fetchone())
        self.assertEqual(tuple(self.db.execute("SELECT state, answer FROM jobs").fetchone()),
                         ("received", "changed"))

    def test_atomic_save_failure_cleans_up(self):
        from discovery.sources import save

        path = self.home / "target"
        path.write_bytes(b"old")
        expected = set(self.home.iterdir())
        for step in ("fsync", "replace"):
            with patch("discovery.sources.os." + step, side_effect=OSError), self.assertRaises(OSError):
                save(path, b"new")
            self.assertEqual(path.read_bytes(), b"old")
            self.assertEqual(set(self.home.iterdir()), expected)

    def test_concurrent_key_creation(self):
        from concurrent.futures import ThreadPoolExecutor
        from discovery.review import mac
        from threading import Barrier

        start = Barrier(8, timeout=10)
        def sign(_):
            start.wait()
            return mac(self.home, self.src, True)
        with ThreadPoolExecutor(8) as pool:
            signatures = set(pool.map(sign, range(8)))
        self.assertEqual(signatures, {mac(self.home, self.src)})
        self.assertEqual((self.home / "review.key").stat().st_mode & 0o777, 0o600)

    def test_serve_ignores_missing_or_malformed_stop_marker_and_honors_new_request(self):
        from discovery import __main__ as cli
        import time

        marker = self.home / "stop"
        marker.write_text("broken")
        self.db.execute("UPDATE control SET paused=1")
        def advance(_):
            if marker.exists():
                marker.unlink()
            else:
                marker.write_text(str(time.time_ns()))
        with patch.object(cli.signal, "signal"), patch.object(cli, "register"), patch.object(
            cli.time, "sleep", side_effect=advance
        ) as wait, patch.object(cli, "run_one") as send:
            cli.serve(self.db, self.home, 1, False)
            self.assertEqual(wait.call_count, 2)
            send.assert_not_called()

    def test_status_closes_connection(self):
        from discovery import __main__ as cli
        import sqlite3

        session = connect(self.home)
        with patch("sys.argv", ["discovery", "status"]), patch.object(cli, "register"), patch.object(
            cli, "connect", return_value=session
        ), patch.object(cli.os, "umask"):
            self.assertEqual(cli.main()["nodes"], 0)
        with self.assertRaises(sqlite3.ProgrammingError):
            session.execute("SELECT 1")

    def test_concurrent_insert_compares_only_new_rows_and_preserves_duplicates(self):
        from discovery import queue
        original = queue.similar
        snapshots = []
        def compare(db, c, *, after, through):
            self.assertFalse(db.in_transaction)
            result = original(db, c, after=after, through=through)
            snapshots.append((after, through))
            if len(snapshots) == 1:
                db.execute("INSERT INTO candidates(id,body) VALUES(?,?)", ("other", dump(c)))
            return result
        first = self.submit()
        with patch.object(queue, "similar", compare):
            second = self.submit(note="second")
        self.assertEqual(snapshots, [(0, 1), (1, 2)])
        self.assertEqual(self.state(second), "duplicate")
        near = self.db.execute("SELECT near FROM candidates WHERE id=?", (second,)).fetchone()[0]
        self.assertEqual(json.loads(near), [first, "other"])
