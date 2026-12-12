"""No production connections. Exercise recovery and admission against isolated queues."""

import json
import unittest
from unittest.mock import patch

import host
from . import test_discovery_cycle as fixtures
from discovery import capacity, cycle, local, rolling
from discovery.queue import claim, close_unanswered, dump, enqueue, execute_claim, recover


class ReservedSlots(unittest.TestCase):
    def setUp(self):
        self.fixture = f = fixtures.Scheduled()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.db, self.home, self.src = f.db, f.home, f.src

    def unknown(self):
        key = enqueue(self.db, "two", self.src["evidence"])
        job = claim(self.db, self.src, 0, key)
        with patch.object(local, "check"), patch.object(local, "complete", side_effect=TimeoutError):
            execute_claim(self.db, job)
        return key

    def test_timeout_does_not_replay_or_starve_independent_work(self):
        key = self.unknown()
        child = enqueue(self.db, "two", "sha", "depends", key, 2)
        grandchild = enqueue(self.db, "flat", "sha", "nested", child)
        contrast = enqueue(self.db, "flat", "sha", "contrast")
        self.db.execute("INSERT INTO contrasts VALUES(?,?,?,?)", (contrast, key, "{}", "blocked"))
        self.assertIsNone(claim(self.db, self.src, 0, child))
        self.assertIsNone(claim(self.db, self.src, 0, contrast))
        cycle.plan(self.db, self.src)
        self.assertEqual(cycle.summarize(self.db)["states"]["waiting_local"], 3)
        # The unknown slot is both recent and reserved. Count it only once.
        _, jobs = rolling.admit(self.db, self.home, self.src, 4, 30)
        self.assertEqual(len(jobs), 3)
        self.assertTrue({key, child, contrast, grandchild}.isdisjoint(j[0] for j in jobs))
        recover(self.db)
        self.assertEqual(cycle.reserved_lanes(self.db), 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM events WHERE event='sent'").fetchone()[0], 1)
        event_id = self.db.execute("SELECT rowid FROM events WHERE event='sent'").fetchone()[0]
        close_unanswered(self.db, key, event_id, "fixture closed")
        self.assertEqual(cycle.reserved_lanes(self.db), 0)
        self.assertEqual(cycle.summarize(self.db)["states"]["blocked_dependency"], 3)
        self.assertIsNone(claim(self.db, self.src, 0, key))

    def test_all_lanes_reserved_blocks_only_local_sends(self):
        cycle.plan(self.db, self.src)
        self.db.execute("UPDATE jobs SET state='uncertain' WHERE id IN (SELECT id FROM jobs LIMIT 4)")
        with (
            patch.object(capacity, "sample", return_value=dict(peak=55, free=30)),
            patch.object(capacity, "server_limit", return_value=4),
            patch.object(local, "check") as check,
            patch.object(local, "complete") as send,
        ):
            self.assertEqual(rolling.run(self.db, self.home, 30), "reconciliation_required")
            check.assert_not_called()
            send.assert_not_called()
        self.assertEqual(cycle.reserved_lanes(self.db), 4)

    def test_crash_reserves_three_and_reviewer_can_publish(self):
        candidate = self.fixture.seed()
        for branch in ("two", "equal", "yield"):
            key = enqueue(self.db, branch, "sha")
            claim(self.db, self.src, 0, key)
            self.db.execute("UPDATE jobs SET state='sending' WHERE id=?", (key,))
        recover(self.db)
        with (
            patch.object(host, "HOME", self.home),
            patch.object(capacity, "sample", return_value=dict(peak=56, free=40)),
            patch("discovery.review.codex", side_effect=fixtures.approved) as audit,
        ):
            state = host.status(self.db)
            self.assertEqual((state["reserved_lanes"], state["local_in_flight"]), (3, 0))
            host.act(self.db, "reviewer")
            audit.assert_called_once()
        self.assertEqual(
            self.db.execute("SELECT state FROM jobs WHERE id=?", (candidate,)).fetchone()[0], "imported"
        )
        for i in range(4):
            enqueue(self.db, "response", "sha", str(i))
        _, jobs = rolling.admit(self.db, self.home, self.src, 4, 0)
        self.assertEqual(len(jobs), 1)

    def test_replacement_after_timeout_respects_dynamic_ceiling(self):
        key = self.unknown()
        with (
            patch.object(capacity, "sample", return_value=dict(peak=58, free=17)),
            patch.object(capacity, "server_limit", return_value=4),
            patch.object(local, "check"),
            patch.object(
                local,
                "complete",
                return_value=dict(content=dump(dict(result="none", reason="fixture")), finish="stop"),
            ) as send,
        ):
            rolling.run(self.db, self.home, 30)
            self.assertEqual(send.call_count, 1)
            self.assertNotEqual(json.loads(send.call_args.args[0][-1]["content"])["id"], key)

    def test_unknown_does_not_reduce_capacity_twice(self):
        key = self.unknown()
        capacity.record(
            self.db, "timeout", 2, [dict(peak=55, free=30)], [dict(state="uncertain", status=None)]
        )
        last = json.loads(
            self.db.execute("SELECT detail FROM events WHERE event='load_sample'").fetchone()[0]
        )
        self.assertIsNone(last["quality"])
        self.assertEqual((last["unanswered"], last["stopped"]), (1, 0))
        self.assertEqual(capacity.lanes(dict(peak=55, free=30), last, 2) - cycle.reserved_lanes(self.db), 1)
        self.assertNotIn(key, cycle.ready(self.db, self.src, 4, None))

    def test_manual_dispatch_keeps_reserved_lane(self):
        self.unknown()
        ticket = cycle.issue(self.db, self.home)["ticket"]
        sample = dict(peak=58, free=30)
        with (
            patch.object(cycle, "ROOT", self.home.parent),
            patch.object(capacity, "capacity", return_value=(2, sample)),
            patch.object(capacity, "sample", return_value=sample),
            patch.object(local, "check"),
            patch.object(
                local,
                "complete",
                return_value=dict(content=dump(dict(result="none", reason="fixture")), finish="stop"),
            ) as send,
        ):
            items = cycle.dispatch(self.db, self.home, 2, 0, None, ticket)
        self.assertEqual(len(items), 1)
        send.assert_called_once()
        self.assertEqual(cycle.reserved_lanes(self.db), 1)

    def test_timeout_during_pump_keeps_other_lane_open(self):
        # Admit one request first. As capacity rises, fill only the other lane.
        sample = dict(peak=58, free=30)

        def width(*args):
            return (2 if cycle.reserved_lanes(self.db) else 1), sample

        answer = dict(content=dump(dict(result="none", reason="fixture")), finish="stop")
        with (
            patch.object(capacity, "capacity", side_effect=width),
            patch.object(capacity, "sample", return_value=sample),
            patch.object(local, "check"),
            patch.object(local, "complete", side_effect=[TimeoutError(), answer]) as send,
        ):
            rolling.run(self.db, self.home, 30)
        self.assertEqual(send.call_count, 2)
        self.assertEqual(cycle.reserved_lanes(self.db), 1)
        self.assertEqual(cycle.summarize(self.db)["states"]["none"], 1)

    def test_memory_direct_read_and_fallback(self):
        with (
            patch.object(capacity, "memory_free", return_value=23),
            patch(
                "discovery.capacity.subprocess.check_output", return_value="[TCMb] 72.3\nTp01: 83.2 °C"
            ) as sample,
        ):
            reading = capacity.sample()
            self.assertEqual((reading["free"], reading["peak"]), (23, 83.2))
            sample.assert_called_once()
        with (
            patch.object(capacity, "memory_free", return_value=None),
            patch(
                "discovery.capacity.subprocess.check_output",
                side_effect=["[TCMb] 72.3", "free percentage: 11%"],
            ),
        ):
            self.assertEqual(capacity.stop_reason(capacity.sample()), "memory")
