"""Isolated integration tests. No oMLX, cloud calls or writes to the production graph."""

import json
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from discovery import cycle
from discovery.physics import in_branch, slopes
from discovery.queue import claim, connect, dump, enqueue, event, finish
from discovery.review import inspect, lookup, review, rollback
from .test_discovery import example


def approved(bundle, home):
    return dict(
        id=bundle["id"],
        version=bundle["version"],
        digest=bundle["digest"],
        decision="approve",
        layer="derived",
        reason="fixture only",
        scope="instance",
        independent="test moment check",
        next="response",
    )


class Scheduled(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "live"
        self.db = connect(self.home)
        self.addCleanup(self.db.close)
        self.src = dict(
            snapshot="s",
            evidence="sha",
            sources=[dict(record="original")],
            prior=dict(finding=[]),
            bridge="model",
        )
        for module in ("discovery.cycle", "discovery.review"):
            mock = patch(module + ".freeze", return_value=self.src)
            mock.start()
            self.addCleanup(mock.stop)

    def seed(self, x=None):
        key = enqueue(self.db, "flat", "sha")
        claim(self.db, self.src, 0)
        c = example(key)
        if x:
            c["example"] = x
        self.db.execute(
            "UPDATE jobs SET state='received', answer=? WHERE id=?",
            (dump(dict(content=dump(c), finish="stop")), key),
        )
        finish(self.db, key)
        return key

    def tick(self, role):
        ticket = cycle.issue(self.db, self.home)["ticket"] if role == "dispatch" else None
        return cycle.cycle(self.db, self.home, role, 2, 900, ticket=ticket)

    def test_two_requests_overlap_and_cooldown(self):
        start = threading.Barrier(2, timeout=5)

        def local(messages):
            start.wait()
            return dict(content=dump(dict(result="none", reason="fixture")), finish="stop")

        with patch("discovery.local.check"), patch("discovery.local.complete", side_effect=local) as calls:
            first = self.tick("dispatch")
            self.assertEqual(first["states"]["none"], 2)
            self.assertEqual(len(set(i["id"] for i in first["items"])), 2)
            self.assertEqual(self.tick("dispatch")["items"], [])
            self.assertEqual(calls.call_count, 2)

    def test_review_publish_and_rollback(self):
        key = self.seed()
        with patch("discovery.review.codex", side_effect=approved) as calls:
            result = self.tick("publish")
            self.assertEqual(result["items"][0]["target"], "derived-" + key)
            self.assertEqual(lookup(self.home, "original"), lookup(self.home, "derived-" + key))
            self.assertEqual(self.tick("publish")["items"], [])
            self.assertEqual(calls.call_count, 1)
        rollback(self.db, key, True)
        self.assertFalse(lookup(self.home))

    def test_interrupted_after_approval(self):
        self.seed()
        with patch("discovery.review.codex", side_effect=approved) as calls:
            with patch("discovery.cycle.install", side_effect=OSError), self.assertRaises(OSError):
                self.tick("publish")
            self.assertEqual(self.tick("publish")["nodes"], 1)
            self.assertEqual(calls.call_count, 1)

    def test_protect_pause_and_uncertain_review(self):
        key = self.seed()
        with patch("discovery.review.codex") as calls:
            self.db.execute("UPDATE control SET paused=1")
            self.assertTrue(self.tick("publish")["paused"])
            self.assertTrue(self.tick("dispatch")["paused"])
            self.db.execute("UPDATE control SET paused=0")
            event(self.db, key, "codex_sent", "unconfirmed")
            self.assertEqual(self.tick("publish")["unconfirmed_reviews"], [key])
            calls.assert_not_called()

    def test_authorized_retry_is_bound_to_one_send_and_digest(self):
        key = self.seed()
        digest = inspect(self.db, key, self.src)["digest"]
        event(self.db, key, "codex_sent", digest)
        original = self.db.execute("SELECT max(rowid) FROM events").fetchone()[0]
        with patch("discovery.review.codex", side_effect=TimeoutError) as calls:
            with self.assertRaises(ValueError):
                review(self.db, self.home, key, retry_event=original - 1, reason="test")
            with self.assertRaises(TimeoutError):
                review(self.db, self.home, key, retry_event=original, reason="test")
            with self.assertRaises(ValueError):
                review(self.db, self.home, key, retry_event=original, reason="test")
            calls.assert_called_once()
        self.assertEqual(cycle.summarize(self.db)["unconfirmed_reviews"], [key])
        self.assertFalse(lookup(self.home))
        reply = dict(content=dump(dict(result="none", reason="fixture")), finish="stop")
        with patch("discovery.local.check"), patch("discovery.local.complete", return_value=reply):
            sent = self.tick("dispatch")["items"]
        self.assertTrue(sent)
        self.assertNotIn(key, [item["id"] for item in sent])
        self.assertEqual(cycle.summarize(self.db)["unconfirmed_reviews"], [key])

    def test_retry_does_not_block_other_signed_jobs_or_repeat_on_success(self):
        key = self.seed()
        digest = inspect(self.db, key, self.src)["digest"]
        event(self.db, key, "codex_sent", digest)
        original = self.db.execute("SELECT max(rowid) FROM events").fetchone()[0]

        def verify_during_retry(bundle, home):
            with self.assertRaises(BlockingIOError):
                review(self.db, home, key, retry_event=original, reason="duplicate")
            handoff = cycle.issue(self.db, home)
            self.assertTrue(handoff["ticket"])
            self.assertNotIn(key, handoff["jobs"])
            return approved(bundle, home)

        with patch("discovery.review.codex", side_effect=verify_during_retry) as calls:
            review(self.db, self.home, key, retry_event=original, reason="test")
            with self.assertRaises(ValueError):
                review(self.db, self.home, key, retry_event=original, reason="test")
            self.assertEqual(self.tick("publish")["nodes"], 1)
            calls.assert_called_once()

    def test_open_problem_not_a_proof(self):
        self.seed()

        def opened(bundle, home):
            return dict(approved(bundle, home), layer="open")

        with patch("discovery.review.codex", side_effect=opened):
            self.tick("publish")
        self.assertEqual(lookup(self.home)[0]["statement"]["status"], "open_question")

    def test_rejection_generates_two_bounded_contrasts(self):
        self.seed(dict(E=[100, 200, 300], k=[10, 50, 10], q=[50] * 3, n=[1] * 3, D=[100] * 3))

        def rejected(bundle, home):
            return dict(approved(bundle, home), decision="reject", layer="none")

        with patch("discovery.review.codex", side_effect=rejected):
            self.assertEqual(self.tick("publish")["nodes"], 0)
        for _ in range(2):
            cycle.extend(self.db, self.home, self.src)
        tasks = self.db.execute("SELECT job,inputs FROM contrasts").fetchall()
        self.assertEqual(sorted(json.loads(r[1])["k"][-1] for r in tasks), [9, 11])
        key, messages = claim(self.db, self.src, 0, tasks[0][0])
        self.assertEqual(json.loads(messages[1]["content"])["fixed"], json.loads(tasks[0][1]))
        self.db.execute(
            "UPDATE jobs SET state='received',answer=? WHERE id=?",
            (dump(dict(content=dump(example(key)), finish="stop")), key),
        )
        finish(self.db, key)
        self.assertEqual(
            self.db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()[0], "invalid"
        )

    def test_pause_after_claim_preserves_jobs(self):
        def pause():
            with closing(connect(self.home)) as control:
                control.execute("UPDATE control SET paused=1")

        with patch("discovery.local.check", side_effect=pause), patch("discovery.local.complete") as send:
            result = self.tick("dispatch")
        self.assertTrue(result["paused"])
        self.assertEqual(result["states"], {"queued": 5})
        send.assert_not_called()

    def test_signed_contrast_yields_bounded_distinct_questions(self):
        x = dict(E=[100, 200, 300], k=[1, 10, 2], q=[100] * 3, n=[1] * 3, D=[10] * 3)
        key = self.seed(x)
        self.db.execute("INSERT INTO contrasts VALUES(?,?,?,?)", (key, "seed", dump(x), "case"))
        cycle.extend(self.db, self.home, self.src)
        self.assertEqual(self.db.execute("SELECT count(*) FROM contrasts").fetchone()[0], 1)
        with patch("discovery.review.codex", side_effect=approved):
            self.tick("publish")
        for _ in range(2):
            cycle.extend(self.db, self.home, self.src)
        rows = self.db.execute(
            "SELECT job,branch,inputs FROM contrasts JOIN jobs ON job=jobs.id WHERE anchor=?", (key,)
        ).fetchall()
        self.assertEqual(sorted(r["branch"] for r in rows), ["flat", "flat", "yield"])
        for job, branch, raw in rows:
            changed = json.loads(raw)
            self.assertTrue(in_branch(changed, branch))
            self.assertEqual(sum(i != j for k in x for i, j in zip(x[k], changed[k])), 1)
            a, b = slopes(changed)
            self.assertGreater(a * b, 0)
        first = cycle.ready(self.db, self.src, 2, None)
        branches = self.db.execute("SELECT DISTINCT branch FROM jobs WHERE id IN (?,?)", first)
        self.assertEqual(len(branches.fetchall()), 2)
        job, messages = claim(self.db, self.src, 0, rows[0]["job"])
        task = json.loads(messages[1]["content"])
        for name, slope in zip(("survivors", "photons"), slopes(task["fixed"])):
            sums = task["weight_sums"][name]
            self.assertEqual(slope * sums["sum_w"] ** 2,
                             sums["sum_wE"] * sums["sum_wk"] - sums["sum_wEk"] * sums["sum_w"])
        c = dict(example(job, "not_opposite"), example=task["fixed"])
        self.db.execute("UPDATE jobs SET state='received',answer=? WHERE id=?",
                        (dump(dict(content=dump(c), finish="stop")), job))
        finish(self.db, job)
        with patch("discovery.review.codex", side_effect=approved):
            self.tick("publish")
        cycle.extend(self.db, self.home, self.src)
        self.assertFalse(self.db.execute("SELECT 1 FROM contrasts WHERE anchor=?", (job,)).fetchone())

    def test_early_wake_waits_without_consuming_ticket_and_honors_pause(self):
        handoff = cycle.issue(self.db, self.home, 4)
        self.assertEqual(len(handoff["jobs"]), 4)
        with self.assertRaises(ValueError):
            cycle.issue(self.db, self.home, -1)
        self.db.execute("UPDATE control SET next=120")
        with patch("discovery.cycle.time.time", return_value=100), patch("discovery.cycle.time.sleep") as wait:
            wait.side_effect = lambda seconds: self.db.execute("UPDATE control SET paused=1")
            cycle.await_cooldown(self.db, self.home, handoff["ticket"])
            wait.assert_called_once_with(5)
        self.db.execute("UPDATE control SET paused=0")
        self.assertEqual(cycle.inbox(self.db, self.home)["ticket"], handoff["ticket"])

    def test_only_latest_batch_size_can_dispatch(self):
        small = cycle.issue(self.db, self.home, 1)
        large = cycle.issue(self.db, self.home, 2)
        self.assertEqual(cycle.inbox(self.db, self.home)["ticket"], large["ticket"])
        with patch("discovery.local.check") as check:
            self.assertEqual(cycle.dispatch(self.db, self.home, 2, 900, None, small["ticket"]), [])
            check.assert_not_called()
        restored = cycle.issue(self.db, self.home, 1)
        self.assertEqual(restored["ticket"], cycle.inbox(self.db, self.home)["ticket"])
        self.assertEqual(restored["jobs"], small["jobs"])

    def test_approval_before_dispatch_and_replay_protection(self):
        k = self.seed()
        self.assertEqual(cycle.issue(self.db, self.home)["waiting"], [k])
        self.assertIsNone(cycle.inbox(self.db, self.home)["ticket"])
        with patch("discovery.review.codex", side_effect=approved):
            self.tick("publish")
        ticket = cycle.issue(self.db, self.home)["ticket"]
        self.assertEqual(cycle.inbox(self.db, self.home)["ticket"], ticket)
        self.assertFalse(cycle.issue(self.db, self.home)["created"])
        with (
            patch("discovery.local.check"),
            patch(
                "discovery.local.complete",
                return_value={"finish": "stop", "content": dump({"result": "none", "reason": "fixture"})},
            ) as sends,
        ):
            for _ in range(2):
                cycle.cycle(self.db, self.home, "dispatch", 2, 900, ticket=ticket)
            self.assertEqual(sends.call_count, 2)
        self.assertIsNone(cycle.inbox(self.db, self.home)["ticket"])

    def test_missing_ticket_tampering_and_source_change(self):
        with self.assertRaises(ValueError):
            cycle.cycle(self.db, self.home, "dispatch", 2, 900)
        ticket = cycle.issue(self.db, self.home)["ticket"]
        with (
            patch("discovery.cycle.freeze", return_value=dict(self.src, evidence="new")),
            self.assertRaises(ValueError),
        ):
            cycle.cycle(self.db, self.home, "dispatch", 2, 900, ticket=ticket)
        self.db.execute("UPDATE trusted.handoffs SET mac='invalid'")
        with self.assertRaises(ValueError):
            cycle.inbox(self.db, self.home)
        with self.assertRaises(ValueError):
            cycle.cycle(self.db, self.home, "dispatch", 2, 900, ticket=ticket)

    def test_cooldown_preserves_ticket_and_unknown_is_omitted_from_reissue(self):
        ticket = cycle.issue(self.db, self.home)["ticket"]
        self.db.execute("UPDATE control SET next=?", (time.time() + 900,))
        self.assertEqual(cycle.cycle(self.db, self.home, "dispatch", 2, 900, ticket=ticket)["items"], [])
        self.assertEqual(cycle.inbox(self.db, self.home)["ticket"], ticket)
        self.db.execute("UPDATE jobs SET state='uncertain' WHERE branch='two'")
        fresh = cycle.issue(self.db, self.home)
        self.assertEqual(cycle.reserved_lanes(self.db), 1)
        self.assertNotIn(self.db.execute("SELECT id FROM jobs WHERE branch='two'").fetchone()[0], fresh["jobs"])
        self.assertEqual(cycle.inbox(self.db, self.home)["ticket"], fresh["ticket"])

    def test_daily_only_delivers_once_across_workers(self):
        from concurrent.futures import ThreadPoolExecutor
        marker = self.home / "last-day"
        marker.write_text("2026-12-10")
        start = threading.Barrier(2, timeout=5)
        def rollover():
            with closing(connect(self.home)) as db:
                start.wait()
                cycle.daily(db, self.home, refresh=False)
        with patch.object(cycle, "today", return_value="2026-12-12"), patch.object(
            cycle, "report"
        ) as deliver, ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(rollover) for _ in range(2)]
            for job in jobs:
                job.result()
        self.assertEqual([c.args[2] for c in deliver.call_args_list], ["2026-12-10", "2026-12-11"])
        self.assertTrue(all(c.kwargs["deliver"] for c in deliver.call_args_list))
        self.assertEqual(marker.read_text(), "2026-12-12")

    def test_busy_review_is_skipped_without_unlocking_owner(self):
        from discovery.review import review_lock

        key = self.seed()
        with review_lock(self.home, key), patch("discovery.review.codex", side_effect=approved) as send:
            self.assertEqual(cycle.publish(self.db, self.home, 2), [])
            send.assert_not_called()
            with self.assertRaises(BlockingIOError):
                review(self.db, self.home, key)
        with patch("discovery.review.codex", side_effect=approved):
            self.assertEqual(len(cycle.publish(self.db, self.home, 2)), 1)
        self.assertEqual(list((self.home / "review-locks").iterdir()), [])

    def test_review_lock_rejects_a_stale_open_handle(self):
        from discovery.review import review_lock

        with review_lock(self.home, "fixture") as lock:
            path = Path(lock.name)
            stale = path.open("a")
            self.addCleanup(stale.close)
        self.assertFalse(path.exists())
        with review_lock(self.home, "fixture"):
            with patch.object(Path, "open", return_value=stale), self.assertRaises(BlockingIOError):
                with review_lock(self.home, "fixture"):
                    self.fail("stale lock authorized a second reviewer")
            self.assertTrue(path.exists())
        with self.assertRaises(ValueError), review_lock(self.home, "fixture"):
            raise ValueError("interrupted")
        self.assertFalse(path.exists())
        with patch.object(Path, "unlink", side_effect=PermissionError), self.assertWarns(RuntimeWarning):
            with self.assertRaisesRegex(ValueError, "original"), review_lock(self.home, "fixture"):
                raise ValueError("original")
