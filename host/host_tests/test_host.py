import json
import socket
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import host
from discovery import benchmark, capacity, cycle, depth, local, planner
from discovery.queue import claim, dump, enqueue, event, finish
from discovery.review import NotStarted, independent
from .test_discovery import example
from . import test_discovery_cycle as fixtures


class Host(unittest.TestCase):
    def setUp(self):
        registration = patch("host.register")
        registration.start()
        self.addCleanup(registration.stop)
        fixture = fixtures.Scheduled()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.f = fixture
        self.db = fixture.db
        self.home = fixture.home
        self.src = fixture.src

    def test_isolated_benchmark_uses_live_profile_and_exact_answers(self):
        for i, case in enumerate(benchmark.CASES):
            doc = local.generation_request(benchmark.messages(i))
            self.assertEqual(doc["reasoning_effort"], "xhigh")
            self.assertEqual((doc["thinking_budget"], doc["max_tokens"]), (32768, 40960))
            self.assertTrue(benchmark.check(i, dump(independent(case))))
            self.assertFalse(benchmark.check(i, '["0","0"]'))
            self.assertFalse(benchmark.check(i, '["1/0","1"]'))
        self.assertEqual(benchmark.stop_reason({"peak": None, "free": 32}), "missing_sensors")
        self.assertTrue(benchmark.stop_reason({"peak": 90, "free": 32}))
        self.assertTrue(benchmark.stop_reason({"peak": 66, "free": 11}))
        self.assertFalse(benchmark.stop_reason({"peak": 70, "free": 27}))

    def test_pressure_and_quality(self):
        cold = dict(peak=52, free=35)
        last = dict(limit=4, count=4, quality=1, errors=0, stopped=0, **cold)
        lanes = capacity.lanes
        self.assertEqual(lanes(cold, None, 8), 4)
        self.assertEqual(lanes(cold, last, 8), 4)
        self.assertEqual(lanes(cold, dict(last, quality=.25), 8), 3)
        self.assertEqual(lanes(cold, dict(last, peak=81), 8), 4)
        self.assertEqual(lanes(dict(cold, peak=99.9), last, 8), 4)
        self.assertEqual(lanes(dict(cold, free=11), last, 8), 0)
        self.assertEqual(lanes(dict(cold, peak=None), last, 8), 0)

    def test_heat_admission_and_recovery(self):
        last = dict(limit=4, count=4, quality=1, errors=0, peak=100, free=24, stopped=1)
        for peak, free, width in [(100, 30, 0), (94, 30, 0), (90, 30, 0), (72, 30, 3), (56, 17, 2)]:
            self.assertEqual(capacity.lanes(dict(peak=peak, free=free), last, 8), width)
        self.assertEqual(capacity.lanes(dict(peak=60, free=31), last, 1), 1)
        recovered = dict(last, stopped=0, limit=2)
        self.assertEqual(capacity.lanes(dict(peak=60, free=31), recovered, 8), 4)
        self.assertEqual(capacity.lanes(dict(peak=90, free=31), recovered, 8), 3)
        self.assertEqual(capacity.lanes(dict(peak=60, free=31), dict(recovered, quality=.25), 8), 1)

    def test_only_one_socket_per_hot_sample(self):
        channels = []
        for i in range(4):
            channel = local.Channel()
            channel.sock, peer = socket.socketpair()
            self.addCleanup(channel.sock.close)
            self.addCleanup(peer.close)
            channels.append((str(i), channel))
        for peak, expected in [(100, "3"), (99.9, None), (101, "2"), (100, "1"), (100, "0"), (102, None)]:
            self.assertEqual(cycle.reduce_one(self.db, channels, dict(peak=peak, free=25)), expected)
        self.assertEqual(self.db.execute("SELECT count(*) FROM events WHERE event='resource_step'").fetchone()[0], 4)

    def test_interrupted_job_never_becomes_a_candidate_or_retries(self):
        from discovery.queue import execute_claim
        offer = cycle.issue(self.db, self.home, 1)
        job = claim(self.db, self.src, 0, offer["jobs"][0], offer["ticket"])
        channel = local.Channel()
        client, peer = socket.socketpair()
        client.settimeout(3)
        peer.settimeout(3)
        self.addCleanup(client.close)
        self.addCleanup(peer.close)

        def interrupt():
            peer.recv(65536)
            # getresponse waits for headers on the connected request.
            for _ in range(200):
                if channel.stop("temperature"):
                    return
                time.sleep(.005)
            self.fail("no open connection")

        def connect(conn):
            with channel.lock:
                channel.sock = conn.sock = client

        with patch("discovery.local.check"), patch("discovery.local.headers", return_value={}), patch.object(
            channel, "connect", connect
        ), ThreadPoolExecutor(1) as pool:
            stopped = pool.submit(interrupt)
            execute_claim(self.db, job, channel)
            stopped.result()
        row = self.db.execute("SELECT state, reason, answer FROM jobs WHERE id=?", (job[0],)).fetchone()
        self.assertEqual(tuple(row), ("resource_stopped", "temperature", None))
        self.assertNotIn(job[0], cycle.ready(self.db, self.src, 20, None))
        item = dict(state=row[0], status=None)
        start = time.time()
        capacity.record(self.db, offer["ticket"], 1, [dict(peak=100, free=30)], [item])
        self.assertGreaterEqual(self.db.execute("SELECT next FROM control").fetchone()[0], start + 60)
        with patch("discovery.capacity.sample", return_value=dict(peak=60, free=30)):
            capacity.capacity(self.db)
        data = json.loads(self.db.execute("SELECT detail FROM events WHERE event='tuning'").fetchone()[0])
        self.assertEqual(data["stopped"], 1)
        self.assertIsNone(data["quality"])

    def test_full_interval_and_wrong_endpoint(self):
        c = example("test")
        x = c["example"]
        axis = dict(field="k", index=2)
        task = dict(self.src, branch="flat", fixed=x, axis=axis, id="test")
        c["opposite_ranges"] = depth.scan(x, "flat", axis, independent)
        self.assertEqual(depth.evaluate(c, task)["status"], "proved")
        c["opposite_ranges"][0][0] -= 1
        self.assertEqual(depth.evaluate(c, task)["status"], "refuted")

    def test_two_populations_intersection_first_difference_and_legacy(self):
        c = example("dual")
        x = c["example"]
        axis = dict(field="k", index=1)
        task = dict(self.src, id="dual", branch="flat", fixed=x, axis=axis, require_baseline=True)
        c.update(baseline_slopes=independent(x), opposite_ranges=[[5, 100]])
        legacy = depth.evaluate(c, task)
        self.assertEqual(legacy["status"], "proved")
        self.assertNotIn("comparison", legacy["sweep"])
        task["population_control"] = dict(index=2, value=2)
        c.update(control_ranges=[[4, 6]], common_ranges=[[5, 6]], first_change=4)
        checks = depth.evaluate(c, task)
        self.assertEqual((checks["status"], checks["scan_points"]), ("proved", 200))
        for field, bad in (("common_ranges", [[4, 6]]), ("control_ranges", []), ("first_change", None)):
            with self.subTest(field=field):
                self.assertEqual(depth.evaluate(dict(c, **{field: bad}), task)["status"], "refuted")
        with self.assertRaises(ValueError):
            depth.validate_answer(dict(c, first_change=True), task)
        task["axis"] = dict(field="k", index=0)
        c.update(opposite_ranges=[[1, 1]], control_ranges=[[1, 1]], common_ranges=[[1, 1]], first_change=None)
        self.assertEqual(depth.evaluate(c, task)["status"], "proved")
        self.assertEqual(depth.control(dict(x, n=[1, 100, 1]), dict(field="n", index=2)),
                         dict(index=1, value=99))

    def test_reasoning_profile_and_context_preflight(self):
        with patch("discovery.local.request", return_value=dict(data=[dict(id=local.MODEL, max_model_len=32768)])):
            with self.assertRaises(local.Offline):
                local.check()
        reply = dict(model=local.MODEL, choices=[dict(message=dict(content="{}"), finish_reason="stop")])
        with patch("discovery.local.request", return_value=reply) as send:
            for output in (40960, 45056):
                result = local.complete([dict(role="system", content="test"),
                                         dict(role="user", content=dump(dict(generation=[32768, output])))])
                doc = send.call_args.args[1]
                self.assertEqual((doc["thinking_budget"], doc["max_tokens"]), (32768, output))
                self.assertEqual(doc["reasoning_effort"], "xhigh")
                self.assertEqual(result["reasoning_effort"], doc["reasoning_effort"])
                self.assertEqual((doc["temperature"], doc["top_p"], doc["top_k"]), (.35, .95, 20))
                self.assertTrue(doc["chat_template_kwargs"]["enable_thinking"])
                self.assertEqual(doc["tool_choice"], "none")

    def test_desktop_publishes_only_signed_approvals_after_original_check(self):
        key = self.f.seed()
        with patch("discovery.review.codex", side_effect=fixtures.approved), patch(
            "discovery.cycle.install", side_effect=PermissionError
        ), self.assertRaises(PermissionError):
            self.f.tick("publish")
        with patch.object(host, "HOME", self.home), patch("host.freeze", return_value=self.src) as check, patch(
            "discovery.review.codex"
        ) as reviewer, patch("discovery.local.complete") as model:
            self.db.execute("UPDATE control SET paused=1")
            self.assertEqual(host.act(self.db, "originals"), "paused")
            check.assert_not_called()
            self.db.execute("UPDATE control SET paused=0")
            check.side_effect = PermissionError
            with self.assertRaises(PermissionError):
                host.act(self.db, "originals")
            self.assertEqual(self.db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()[0], "approve")
            check.side_effect = None
            self.assertEqual(host.act(self.db, "originals"), "published")
            check.assert_called_with(self.home, require_original=True)
            self.assertEqual(host.act(self.db, "originals"), "waiting")
            self.assertEqual(self.db.execute("SELECT count(*) FROM graph.nodes").fetchone()[0], 1)
            reviewer.assert_not_called()
            model.assert_not_called()

    def test_desktop_never_reviews_or_accepts_unsigned_jobs(self):
        key = self.f.seed()
        with patch.object(host, "HOME", self.home), patch("host.freeze", return_value=self.src), patch(
            "discovery.review.codex"
        ) as reviewer:
            self.assertEqual(cycle.publish(self.db, self.home, 4, approved_only=True), [])
            self.db.execute("UPDATE jobs SET state='approve' WHERE id=?", (key,))
            with self.assertRaisesRegex(ValueError, "无有效批准"):
                host.act(self.db, "originals")
            self.assertEqual(self.db.execute("SELECT count(*) FROM graph.nodes").fetchone()[0], 0)
            reviewer.assert_not_called()

    def test_old_profile_requires_fresh_handoff(self):
        with patch("discovery.local.EFFORT", "high"):
            old = cycle.issue(self.db, self.home, 2)
        with self.assertRaisesRegex(ValueError, "交接已过期"):
            cycle.dispatch(self.db, self.home, 2, 900, None, old["ticket"])
        with patch.object(host, "HOME", self.home), patch("host.freeze", return_value=self.src), patch.object(
            host, "PLIST", self.home / "agent.plist"
        ):
            self.assertEqual(host.act(self.db, "audit"), "handed_off")
        new = cycle.inbox(self.db, self.home)
        self.assertNotEqual(old["ticket"], new["ticket"])

    def test_spawn_failure_does_not_deadlock(self):
        self.f.seed()
        with patch("discovery.review.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaises(NotStarted):
                self.f.tick("publish")
        self.assertFalse(cycle.summarize(self.db)["unconfirmed_reviews"])
        with patch("discovery.review.codex", side_effect=fixtures.approved):
            self.assertEqual(self.f.tick("publish")["nodes"], 1)

    def test_empty_event_one_plan_signed_handoff_and_replay(self):
        key = self.f.seed()
        self.db.execute("INSERT INTO contrasts VALUES(?,?,?,?)",
                        (key, "base", dump(example(key)["example"]), "old"))
        self.db.execute("UPDATE jobs SET state='none' WHERE state='queued'")
        with patch("discovery.review.codex", side_effect=fixtures.approved):
            self.f.tick("publish")
        for _ in range(2):
            host.mark_empty(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM events WHERE event='queue_empty'").fetchone()[0], 1)
        def choose(home, schema, rule, packet):
            return dict(questions=list(packet["options"])[:1], diagnosis="fixture", test="boundary")
        with patch("discovery.planner.freeze", return_value=self.src), patch("discovery.planner.structured", side_effect=choose) as cli:
            for _ in range(2):
                planner.top_up(self.db, self.home, self.src)
            cli.assert_called_once()
        self.assertIsNone(cycle.inbox(self.db, self.home)["ticket"])
        keys = cycle.issue(self.db, self.home, 8)["jobs"]
        job = self.db.execute("SELECT job FROM axes ORDER BY rowid LIMIT 1").fetchone()[0]
        self.assertIn(job, keys)
        key, messages = claim(self.db, self.src, 0, job)
        task = json.loads(messages[1]["content"])
        c = dict(example(key), example=task["fixed"])
        c["baseline_slopes"] = independent(task["fixed"])
        c["opposite_ranges"] = depth.scan(task["fixed"], task["branch"], task["axis"], independent)
        result = depth.compare(task, c["opposite_ranges"], independent)
        c.update({k: v for k, v in result.items() if k != "population_control"})
        self.db.execute("UPDATE jobs SET state='received',answer=? WHERE id=?",
                        (dump(dict(content=dump(c), finish="stop")), key))
        finish(self.db, key)
        with patch("discovery.review.codex", side_effect=fixtures.approved):
            self.f.tick("publish")
        saved = self.db.execute("SELECT record FROM graph.nodes WHERE id=?", ("derived-" + key,)).fetchone()
        self.assertEqual(json.loads(saved[0])["statement"]["sweep"]["opposite_ranges"], c["opposite_ranges"])

    def test_legacy_heat_does_not_pin_width_or_cut_reasoning(self):
        offer = cycle.issue(self.db, self.home, 2)
        self.db.execute("UPDATE jobs SET state='reject',reason='换算错误' WHERE id=?", (offer["jobs"][0],))
        self.db.execute("UPDATE jobs SET state='imported' WHERE id=?", (offer["jobs"][1],))
        sample = dict(peak=87.5, free=26, quality=1.0, limit=4, count=2, errors=0)
        event(self.db, offer["ticket"], "load_sample", dump(sample))
        for _ in range(2):
            with patch("discovery.capacity.sample", return_value=dict(peak=51, free=35)), patch("discovery.capacity.server_limit", return_value=8):
                self.assertEqual(capacity.capacity(self.db)[0], 4)
        entries = self.db.execute("SELECT detail FROM events WHERE event='tuning'").fetchall()
        self.assertEqual(len(entries), 1)
        self.assertEqual(json.loads(entries[0][0])["quality"], .5)
        _, messages = claim(self.db, self.src, 0)
        task = json.loads(messages[1]["content"])
        self.assertEqual(task["generation"], [32768, 40960])
        self.assertEqual(task["review_metrics"]["outcomes"]["reject"], 1)
        self.assertIn("交叉相乘", task["feedback_check"])

    def test_desktop_refreshes_snapshot_without_approved_jobs(self):
        from discovery import sources

        index = self.home / "reverse-index.json"
        index.write_text(dump(dict(data_sha256="s")))
        (self.home / "original").write_bytes(b"source")
        digest = sources.sha(b"source")
        paper = dict(export="original", pdf="original", sha=digest, fingerprint=digest)

        def reread(home, *, require_original):
            self.assertTrue(require_original)
            version = json.loads(index.read_bytes())["data_sha256"]
            sources.verify_files(home, paper, version, require_original=True)
            return dict(snapshot=version)

        def poll(delay):
            self.assertEqual(delay, 5)
            if sleep.call_count == 2:
                index.write_text(dump(dict(data_sha256="next")))
            elif sleep.call_count == 3:
                plist.exists.return_value = False

        with patch.object(host, "HOME", self.home), patch.object(host, "PLIST") as plist, patch(
            "host.register"
        ), patch.object(sources, "ROOT", self.home.parent), patch.object(sources, "OUT", self.home), patch(
            "host.freeze", side_effect=reread
        ) as check, patch("host.time.sleep", side_effect=poll) as sleep, patch("host.run") as run:
            self.assertTrue(sources.originals_due(self.home))
            host.originals(self.db)
            self.assertEqual(check.call_count, 2)
            run.assert_not_called()
            ready = self.db.execute("SELECT detail FROM events WHERE event='originals_ready' ORDER BY rowid")
            self.assertEqual([r[0] for r in ready], ["s", "next"])
            self.assertFalse(sources.originals_due(self.home))
            path = self.home / "source-check.json"
            record = json.loads(path.read_bytes())
            with patch("discovery.sources.time.time", return_value=record["body"]["at"] + 7200):
                self.assertTrue(sources.originals_due(self.home))
            path.write_text(dump(dict(record, mac="invalid")))
            self.assertTrue(sources.originals_due(self.home))

    def test_cached_attestation_is_bound_and_cannot_authorize_publication(self):
        from discovery import sources
        from pathlib import Path
        import hashlib
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            for name in ("paper", "export"):
                (out / name).write_bytes(b"source")
            digest = hashlib.sha256(b"source").hexdigest()
            paper = dict(export="export", pdf="paper", sha=digest, fingerprint=digest)
            with patch.object(sources, "ROOT", self.home.parent), patch.object(sources, "OUT", out):
                sources.verify_files(self.home, paper, "s")
                read = Path.read_bytes
                def blocked(path):
                    if path.parent == out:
                        raise PermissionError()
                    return read(path)
                with patch.object(Path, "read_bytes", blocked):
                    self.assertIsNone(sources.verify_files(self.home, paper, "s"))
                    with self.assertRaises(PermissionError):
                        sources.verify_files(self.home, paper, "s", True)
                    with self.assertRaises(ValueError):
                        sources.verify_files(self.home, paper, "other")
                    with patch("discovery.sources.time.time", return_value=time.time() + sources.CHECK_TTL + 1), self.assertRaises(ValueError):
                        sources.verify_files(self.home, paper, "s")

    def test_refill_nonempty_queue_then_reuse_ranking_without_cloud(self):
        cycle.plan(self.db, self.src)
        initial = planner.queued(self.db)
        self.assertEqual(len(initial), 5)
        options = {str(i): dict(branch="flat", axis=dict(field="k", index=1),
                                inputs=example("seed")["example"], anchor="seed") for i in range(24)}
        def choose(home, spec, rule, packet):
            self.assertEqual((packet["queued"], packet["target"]), (5, 20))
            return dict(questions=list(packet["options"]), diagnosis="fixture", test="boundary")
        with patch("discovery.planner.freeze", return_value=self.src), patch(
            "discovery.planner.pool", return_value=options
        ), patch("discovery.planner.structured", side_effect=choose) as cli:
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_decision")
            self.assertEqual(planner.queued(self.db)[:5], initial)
            self.assertEqual(len(planner.queued(self.db)), 20)
            self.assertEqual(len(planner.reserve(self.db, "sha")), 9)
            self.assertFalse(planner.reserve(self.db, "other"))
            self.assertIsNone(planner.top_up(self.db, self.home, self.src))
            self.db.execute("UPDATE jobs SET state='none' WHERE id=?", (initial[0],))
            options.pop("15")  # covered elsewhere since selection
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "refilled")
            self.assertEqual(len(planner.queued(self.db)), 20)
            self.assertEqual(len(planner.reserve(self.db, "sha")), 7)
            self.assertEqual(self.db.execute("SELECT count(DISTINCT signature) FROM axes").fetchone()[0], 16)
            cli.assert_called_once()

    def test_refill_recounts_queue_after_selection(self):
        cycle.plan(self.db, self.src)
        opt = dict(branch="flat", axis=dict(field="k", index=1),
                   inputs=example("seed")["example"], anchor="seed")
        def choose(home, spec, rule, packet):
            with self.db:
                self.db.execute("UPDATE jobs SET state='sending' WHERE state='queued'")
                event(self.db, "batch", "leased")
            return dict(questions=list(packet["options"]), diagnosis="fixture", test="boundary")
        with patch("discovery.planner.freeze", return_value=self.src), patch(
            "discovery.planner.pool", return_value={str(i): opt for i in range(25)}
        ), patch("discovery.planner.structured", side_effect=choose):
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_decision")
            self.assertEqual(len(planner.queued(self.db)), 20)
            self.assertEqual(len(planner.reserve(self.db, "sha")), 5)

    def test_refill_preserves_gates_and_pauses_on_change(self):
        for i in range(19):
            enqueue(self.db, "flat", "sha", str(i))
        with patch("discovery.planner.pool", return_value={"one": {}}), patch(
            "discovery.planner.structured"
        ) as cli, patch("discovery.planner.freeze", return_value=self.src):
            self.assertIsNone(planner.top_up(self.db, self.home, self.src))
            self.db.execute("UPDATE jobs SET state='approve' WHERE note='0'")
            self.assertEqual(len(planner.queued(self.db)), 18)
            cli.assert_not_called()
            def pause(*args):
                self.db.execute("UPDATE control SET paused=1")
                return dict(questions=["1"])
            cli.side_effect = pause
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_discarded")
            self.db.execute("UPDATE control SET paused=0")
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "already_planned")
            cli.assert_called_once()
            self.assertEqual(len(planner.queued(self.db)), 18)
            self.assertFalse(planner.reserve(self.db, "sha"))

    def publish_seed(self):
        key = self.f.seed()
        with patch("discovery.review.codex", side_effect=fixtures.approved):
            self.f.tick("publish")
        return key

    def signed_options(self):
        self.publish_seed()
        options = planner.pool(self.db, self.home, self.src)
        self.assertTrue(options)
        return options

    def test_signed_base_can_seed_new_intervals_without_a_contrast(self):
        options = self.signed_options()
        for code, opt in options.items():
            self.assertEqual(code, depth.signature(opt["inputs"], opt["branch"], opt["axis"]))
            self.assertTrue(depth.scan(opt["inputs"], opt["branch"], opt["axis"]))

    def test_unknown_planner_result_is_not_retried(self):
        with patch("discovery.planner.pool", return_value={"a": {}}), patch(
            "discovery.planner.structured", side_effect=TimeoutError
        ) as cli:
            with self.assertRaises(TimeoutError):
                planner.top_up(self.db, self.home, self.src)
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_sent")
            cli.assert_called_once()

    def test_slot_reused_during_slow_generation_and_independent_review(self):
        import threading
        from contextlib import closing
        from discovery.queue import connect

        candidate = self.f.seed()
        # Only three independent tasks can run. Neither the slow request nor
        # the pending approval may prevent number three from using the free slot.
        cycle.plan(self.db, self.src)
        self.db.execute("UPDATE jobs SET state='none' WHERE branch='equal' AND state='queued'")
        slow = threading.Event()
        reviewing = threading.Event()
        replacement = threading.Event()
        release = threading.Event()
        seen = []
        seen_lock = threading.Lock()
        now = time.time() + host.MIN_START_INTERVAL  # Let the seed lease age out.
        guard = 20  # Deadlock guard only. Events and the simulated clock order the steps.

        def complete(messages, channel):
            nonlocal now
            key = json.loads(messages[1]["content"])["id"]
            with seen_lock:
                seen.append(key)
                number = len(seen)
            if number == 1:
                slow.set()
                self.assertTrue(release.wait(guard))
            elif number == 2:
                self.assertTrue(reviewing.wait(guard))
                now += host.MIN_START_INTERVAL
            else:
                replacement.set()
                self.assertTrue(release.wait(guard))
            return dict(content=dump(dict(result="none", reason="fixture")), finish="stop")

        def review(bundle, home):
            reviewing.set()
            self.assertTrue(release.wait(guard))
            return fixtures.approved(bundle, home)

        def background(role):
            with closing(connect(self.home)) as db:
                return host.tick(db) if role == "tick" else host.run(db, role)

        with patch.object(host, "HOME", self.home), patch("host.register"), patch(
            "time.time", side_effect=lambda: now
        ), patch("discovery.capacity.sample", return_value=dict(peak=65, free=30)), patch(
            "discovery.capacity.server_limit", return_value=2
        ), patch("discovery.local.check"), patch("discovery.local.complete", side_effect=complete), patch(
            "discovery.review.codex", side_effect=review
        ) as audit, ThreadPoolExecutor(max_workers=2) as executor:
            dispatch = executor.submit(background, "tick")
            try:
                self.assertTrue(slow.wait(guard))
                self.assertEqual(host.tick(self.db), "busy")
                audit_run = executor.submit(background, "reviewer")
                self.assertTrue(replacement.wait(guard))
                self.assertFalse(dispatch.done())
                self.assertFalse(audit_run.done())
                self.assertEqual(len(set(seen)), 3)
                state = host.status(self.db)
                self.assertEqual(state["local_in_flight"], 2)
                self.assertEqual(state["reviewing"], [candidate])
                self.assertEqual(self.db.execute("SELECT count(*) FROM trusted.handoffs WHERE claimed IS NOT NULL").fetchone()[0], 2)
            finally:
                release.set()
            dispatch.result(timeout=guard)
            audit_run.result(timeout=guard)
            audit.assert_called_once()
            self.assertEqual(cycle.summarize(self.db)["nodes"], 1)
            self.assertEqual(cycle.summarize(self.db)["states"].get("uncertain", 0), 0)

    def test_review_backlog_does_not_consume_queue_or_generation_slots(self):
        from discovery import rolling
        for i in range(20):
            key = enqueue(self.db, "response", "sha", str(i))
            self.db.execute("UPDATE jobs SET state='review' WHERE id=?", (key,))
        tasks = [enqueue(self.db, "flat", "sha", "task-%d" % i) for i in range(20)]
        ticket, leases = rolling.admit(self.db, self.home, self.src, 4, 30)
        self.assertEqual([job[0] for job in leases], tasks[:4])
        self.assertEqual(len(planner.queued(self.db)), 16)
        self.assertIsNone(cycle.verified_handoff(self.db, self.home, ticket))
        self.assertEqual(cycle.summarize(self.db)["states"]["review"], 20)

    def test_pause_while_receiving_retains_answer_without_replacement(self):
        from discovery import rolling
        from discovery.queue import connect
        from contextlib import closing
        def complete(messages, channel):
            with closing(connect(self.home)) as control:
                control.execute("UPDATE control SET paused=1")
            return dict(content=dump(dict(result="none", reason="fixture")), finish="stop")
        with patch("discovery.capacity.sample", return_value=dict(peak=65, free=30)), patch(
            "discovery.capacity.server_limit", return_value=1
        ), patch("discovery.local.check"), patch("discovery.local.complete", side_effect=complete) as send:
            rolling.run(self.db, self.home, 0)
            send.assert_called_once()
        self.assertTrue(cycle.paused(self.db))
        self.assertEqual(cycle.summarize(self.db)["states"], dict(none=1, queued=4))
        self.assertEqual(self.db.execute("SELECT count(answer) FROM jobs").fetchone()[0], 1)

    def test_rolling_pause_uncertainty_and_tampering(self):
        from discovery import rolling
        cycle.plan(self.db, self.src)
        self.db.execute("UPDATE control SET paused=1")
        self.assertEqual(rolling.run(self.db, self.home, 30), "paused")
        self.db.execute("UPDATE control SET paused=0")
        self.db.execute("UPDATE jobs SET state='uncertain' WHERE branch='two'")
        with patch.object(capacity, "capacity", return_value=(1, dict(peak=55, free=30))):
            self.assertEqual(rolling.run(self.db, self.home, 30), "reconciliation_required")
        self.db.execute("UPDATE jobs SET state='queued' WHERE branch='two'")
        original = cycle.sign_handoff
        def corrupt(db, home, body):
            result = original(db, home, body)
            db.execute("UPDATE trusted.handoffs SET mac='bad'")
            return result
        with patch("discovery.cycle.sign_handoff", side_effect=corrupt), self.assertRaisesRegex(ValueError, "签名无效"):
            rolling.admit(self.db, self.home, self.src, 4, 30)
        self.assertEqual(len(planner.queued(self.db)), 5)
        self.assertFalse(self.db.execute("SELECT 1 FROM trusted.handoffs").fetchone())

    def test_short_slot_respects_interval_and_concurrent_approval_is_not_a_gate(self):
        from discovery import rolling
        candidate = self.f.seed()
        self.db.execute("UPDATE jobs SET state='approve' WHERE id=?", (candidate,))
        cycle.plan(self.db, self.src)
        before = len(planner.queued(self.db))
        with patch("discovery.capacity.sample", return_value=dict(peak=65, free=30)), patch(
            "discovery.capacity.server_limit", return_value=4
        ), patch("discovery.local.check"), patch("discovery.local.complete", return_value=dict(
            content=dump(dict(result="none", reason="fixture")), finish="stop")) as send:
            rolling.run(self.db, self.home, 30)
            self.assertEqual(send.call_count, 3)
            self.assertEqual(len(planner.queued(self.db)), before - 3)
            self.assertEqual(cycle.summarize(self.db)["states"]["approve"], 1)

    def test_rolling_dependency_waits_for_signed_parent_and_rechecks_it(self):
        from discovery import rolling
        parent = self.f.seed()
        child = enqueue(self.db, "flat", "sha", "follow", parent, 2)
        self.assertNotIn(child, cycle.ready(self.db, self.src, 8, None))
        unrelated = enqueue(self.db, "yield", "sha")
        self.assertEqual(cycle.ready(self.db, self.src, 8, None), [unrelated])
        with patch("discovery.review.codex", side_effect=fixtures.approved):
            self.f.tick("publish")
        self.assertIn(child, cycle.ready(self.db, self.src, 8, None))
        self.db.execute("UPDATE trusted.reviews SET mac='invalid' WHERE id=?", (parent,))
        with self.assertRaisesRegex(ValueError, "审批无效"):
            rolling.admit(self.db, self.home, self.src, 4, 0)
        self.assertFalse(self.db.execute("SELECT 1 FROM trusted.handoffs").fetchone())

    def test_rolling_cooldown_after_resource_stop(self):
        from discovery import rolling
        cycle.plan(self.db, self.src)
        def interrupt(messages, channel):
            raise local.ResourceStop("temperature")
        with patch("discovery.capacity.sample", return_value=dict(peak=65, free=30)), patch(
            "discovery.capacity.server_limit", return_value=1
        ), patch("discovery.local.check"), patch("discovery.local.complete", side_effect=interrupt) as send:
            start = time.time()
            self.assertEqual(rolling.run(self.db, self.home, 0), "draining")
            self.assertEqual(rolling.run(self.db, self.home, 0), "cooldown")
            send.assert_called_once()
            self.assertGreaterEqual(self.db.execute("SELECT next FROM control").fetchone()[0], start+60)
            states = cycle.summarize(self.db)["states"]
            self.assertEqual((states["resource_stopped"], states["queued"]), (1, 4))

    def test_gap_proposals_have_two_distinguishable_comparisons(self):
        anchor = dict(E=[100, 200, 300], k=[10, 74, 50], n=[1, 1, 1], q=[50]*3, D=[1, 2, 3])
        seeds = [("source", "response", anchor, dict(decision=dict(next="test")))]
        opts = {}
        planner.add_gap_questions(seeds, set(), opts)
        self.assertGreater(len(opts), planner.TARGET)
        for key, opt in opts.items():
            x, axis = opt["inputs"], opt["axis"]
            self.assertEqual(key, depth.signature(x, "response", axis))
            self.assertNotEqual(x["E"][1], anchor["E"][1])
            ranges = depth.scan(x, "response", axis)
            self.assertNotEqual(ranges, depth.scan(anchor, "response", axis))
            task = dict(fixed=x, branch="response", axis=axis, population_control=depth.control(x, axis))
            self.assertIsNotNone(depth.compare(task, ranges)["first_change"])
        seen = set(opts)
        again = {}
        planner.add_gap_questions(seeds, seen, again)
        self.assertFalse(again)
        self.assertEqual(anchor["E"], [100, 200, 300])

    def test_controller_queues_during_review_with_worker_busy(self):
        import fcntl
        for i in range(24):
            event(self.db, str(i), "planner_sent" if i < 2 else "codex_sent")
        event(self.db, "1", "planner_decision")
        key = self.f.seed()
        opt = dict(branch="flat", axis=dict(field="k", index=1),
                   inputs=example("seed")["example"], anchor="seed")
        with patch.object(host, "HOME", self.home), patch("host.freeze", return_value=self.src), patch(
            "discovery.planner.pool", return_value={"one": opt}
        ), patch("discovery.planner.freeze", return_value=self.src), patch(
            "discovery.planner.structured", return_value=dict(questions=["1"], diagnosis="test", test="boundary")
        ) as cli, (self.home / "host.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(host.run(self.db, "controller"), "planner_decision")
            self.assertEqual(host.run(self.db, "refill"), "already_planned")
            self.assertTrue(planner.queued(self.db))
            self.assertIsNone(cycle.issue(self.db, self.home)["ticket"])
            with patch("discovery.review.codex", side_effect=fixtures.approved):
                host.act(self.db, "audit")
            self.assertEqual(self.db.execute("SELECT state FROM jobs WHERE id=?", (key,)).fetchone()[0], "imported")
            cli.assert_called_once()

    def test_correct_range_does_not_prove_wrong_baseline(self):
        c = example("regression", "not_opposite")
        x = dict(E=[100, 200, 300], k=[10, 50, 11], n=[1, 1, 2], q=[100]*3, D=[10, 20, 30])
        task = dict(self.src, id="regression", branch="response", fixed=x,
                    axis=dict(field="n", index=2), require_baseline=True)
        c.update(example=x, opposite_ranges=[[1, 1]], baseline_slopes=["425/2", "337625000/484"])
        self.assertEqual(depth.evaluate(c, task)["status"], "refuted")
        c["baseline_slopes"] = ["425/2", "675250/968"]
        self.assertEqual(depth.evaluate(c, task)["status"], "proved")
        c["baseline_slopes"][1] = "1/0"
        with self.assertRaises(ValueError):
            depth.validate_answer(c, task)

    def test_integer_numerator_aid_matches_pair_expansion(self):
        from discovery.physics import slopes
        x = dict(E=[100, 200, 300], k=[12, 50, 11], n=[1, 1, 1], q=[100]*3, D=[10, 20, 30])
        axis = dict(field="k", index=0)
        ref = depth.numerator_reference(x, "response", axis)
        for v, trial in depth.domain(x, "response", "k", 0):
            totals = [3, sum(k*q*d for k, q, d in zip(trial["k"], trial["q"], trial["D"]))]
            for label, total, slope in zip(("survivors", "photons"), totals, slopes(trial)):
                p = ref[label]
                self.assertEqual(p["a"]*v*v + p["b"]*v + p["c"], slope * total**2)
        photons = ref["photons"]
        self.assertEqual(4 * photons["a"] * photons["c"], 854568000000000000000000)
        self.assertEqual(photons["discriminant"], -526697240000000000000000)

    def test_host_cli(self):
        with patch.object(host, "HOME", self.home), patch.object(host, "service") as service, patch(
            "host.ensure_originals"
        ) as ensure, patch("host.run") as run, patch("host.tick") as tick, patch(
            "host.originals"
        ) as originals, patch("builtins.print") as output:
            host.main(["status"])
            self.assertEqual(json.loads(output.call_args.args[0])["limits"]["min_start_seconds"], 30)
            for role in ("install", "uninstall"):
                host.main([role])
                service.assert_called_with(role)
            host.main(["tick"])
            tick.assert_called_once()
            host.main(["originals"])
            originals.assert_called_once()
            run.return_value = "waiting"
            for role in ("audit", "refill", "controller", "reviewer"):
                host.main([role])
                self.assertEqual(run.call_args.args[1], role)
            self.assertEqual(ensure.call_count, 2)

    def test_axis_none_and_invalid_messages(self):
        for task in ({}, {"axis": dict(field="n", index=0)}):
            self.assertEqual(depth.evaluate(dict(result="none", reason="done"), task),
                             dict(status="none", reason="done"))
            with self.assertRaises(ValueError):
                depth.evaluate(dict(result="none"), task)
        system = dict(role="system", content="task")
        for messages in [[], [{}], [system], [system, dict(role="user")]] + [
            [system, dict(role="user", content=raw)] for raw in ("invalid", "[]", '{"generation":null}')
        ]:
            with self.assertRaises(ValueError):
                local.generation_request(messages)

    def test_chunked_limit_and_http_status(self):
        import http.client
        from unittest.mock import Mock

        response = Mock(status=200, length=None)
        for size in (1_000_000, 1_000_001):
            raw = b"{}" + b" " * (size - 2)
            response.read.side_effect = lambda n: raw[:n]
            if size <= 1_000_000:
                self.assertEqual(local.read_response(response), {})
            else:
                with self.assertRaises(http.client.IncompleteRead):
                    local.read_response(response)
        with patch("http.client.HTTPConnection") as conn, patch.object(local, "headers", return_value={}):
            conn.return_value.getresponse.return_value.__enter__.return_value.status = 503
            usage = benchmark.activity()
            self.assertIsNone(usage["active"])
            self.assertIn("error", usage)

    def test_stop_during_connect_even_if_shutdown_fails(self):
        import errno
        channel = local.Channel()

        def stop(*args):
            self.assertTrue(channel.stop("temperature"))
            return [], [], []
        with patch("discovery.local.socket.socket") as create, patch("discovery.local.select.select", stop), patch(
            "discovery.local.headers", return_value={}
        ):
            sock = create.return_value
            sock.connect_ex.return_value = errno.EINPROGRESS
            sock.shutdown.side_effect = OSError
            with self.assertRaisesRegex(local.ResourceStop, "temperature"):
                local.request("chat/completions", {"messages": []}, channel)
            self.assertIsNone(channel.sock)
            sock.sendall.assert_not_called()
            sock.close.assert_called_once()

    def test_settings_refresh_and_no_tool_exposure(self):
        from pathlib import Path
        from discovery.sources import save

        path = self.home / ".omlx/settings.json"
        with patch.object(Path, "home", return_value=self.home):
            save(path, b'{"scheduler":{"max_concurrent_requests":3}}')
            self.assertEqual(capacity.server_limit(), 3)
            save(path, b'{"scheduler":{"max_concurrent_requests":2},"mcp":{"expose_tools":true,"config_path":"x"}}')
            self.assertEqual(capacity.server_limit(), 2)
            with self.assertRaises(ValueError):
                local.headers()

    def test_tune_malformed_answers_and_missing_job(self):
        keys = [enqueue(self.db, "flat", "sha", str(i)) for i in range(4)]
        for key, answer in zip(keys, ["{", "{}", "null", '{"finish":"length"}']):
            self.db.execute("UPDATE jobs SET state='invalid',answer=? WHERE id=?", (answer, key))
        self.db.execute("INSERT INTO trusted.handoffs VALUES('batch',?,'',NULL)", (dump(dict(jobs=keys)),))
        last = dict(count=4, quality=0)
        self.db.execute("DELETE FROM jobs WHERE id=?", (keys[0],))
        self.assertEqual(capacity.tune(self.db, "batch", last), last)
        enqueue(self.db, "flat", "sha", "0")
        self.db.execute("UPDATE jobs SET state='invalid',answer='{' WHERE id=?", (keys[0],))
        result = capacity.tune(self.db, "batch", last)
        self.assertEqual((result["unknown_finish"], result["truncated"]), (3, 1))

    def test_invalid_selection_does_not_block_next_generation(self):
        with patch.object(planner, "pool", return_value={"a": {}}), patch.object(
            planner, "structured", side_effect=[{}, dict(questions=[], diagnosis="test", test="fixture")]
        ) as send, patch.object(planner, "freeze", return_value=self.src):
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_invalid")
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "already_planned")
            event(self.db, "next", "leased")
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_decision")
            self.assertEqual(send.call_count, 2)

    def test_planner_unknown_is_bound_to_packet_across_generations(self):
        from discovery.review import CloudFailure
        options = {"a": {"condition": "first"}}
        with patch.object(planner, "pool", return_value=options), patch.object(
            planner, "structured", side_effect=[CloudFailure("timeout"), dict(questions=[])]
        ) as send, patch.object(planner, "freeze", return_value=self.src):
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_sent")
            event(self.db, "next", "leased")
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_sent")
            send.assert_called_once()
            options["a"]["condition"] = "new"
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "planner_decision")

    def test_signed_input_skips_scan_but_rejects_modified_checks(self):
        from discovery.review import signed_input, verifier_digest
        key = self.publish_seed()
        with patch.object(depth, "evaluate") as evaluate:
            x, receipt = signed_input(self.db, self.home, key, self.src, verifier_digest())
            self.assertEqual(x, example(key)["example"])
            self.assertEqual(receipt["decision"]["id"], key)
            checks = json.loads(self.db.execute("SELECT checks FROM candidates WHERE id=?", (key,)).fetchone()[0])
            checks["reason"] = "changed"
            self.db.execute("UPDATE candidates SET checks=? WHERE id=?", (dump(checks), key))
            with self.assertRaisesRegex(ValueError, "审批无效"):
                signed_input(self.db, self.home, key, self.src, verifier_digest())
            evaluate.assert_not_called()

    def test_reconcile_planner_requires_exact_unresolved_event(self):
        from discovery import __main__ as cli

        key = "selection"
        event(self.db, key, "planner_sent", "digest")
        def reconcile(rowid):
            args = ["discovery", "reconcile", key, "--live", "--not-sent", "--planner-event", str(rowid),
                    "--reason", "fixture verified no send"]
            with patch("sys.argv", args), patch.object(cli, "ROOT", self.home.parent), patch.object(
                cli, "register"
            ), patch.object(cli.os, "umask"):
                cli.main()
        pending = list(planner.unresolved(self.db))
        self.assertEqual(len(pending), 1)
        rowid = pending[0]["send_event"]
        with self.assertRaises(ValueError):
            reconcile(rowid + 1)
        reconcile(rowid)
        self.assertEqual(list(planner.unresolved(self.db)), [])
        with self.assertRaises(ValueError):
            reconcile(rowid)

    def test_loopback_connection_and_chunked_response(self):
        import http.client
        from contextlib import closing

        channel = local.Channel()
        with closing(socket.socket()) as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            server.settimeout(3)
            conn = http.client.HTTPConnection(*server.getsockname(), timeout=3)
            with patch.object(local.http.client, "HTTPConnection", return_value=conn), patch.object(
                local, "headers", return_value={}
            ), ThreadPoolExecutor(1) as pool:
                result = pool.submit(local.request, "test", {"check": True}, channel)
                with closing(server.accept()[0]) as peer:
                    peer.settimeout(3)
                    raw = b""
                    while b"\r\n\r\n" not in raw or not raw.endswith(b"}"):
                        data = peer.recv(4096)
                        self.assertTrue(data)
                        raw += data
                    peer.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n")
                    self.assertEqual(result.result(timeout=5), {})
            self.assertIsNone(channel.sock)

    def test_crash_requires_manual_closure_bound_to_sent_event(self):
        from discovery import __main__ as cli, queue, rolling

        key = enqueue(self.db, "flat", "sha")
        _, messages = claim(self.db, self.src, 0, key)
        self.db.execute("UPDATE jobs SET state='sending' WHERE id=?", (key,))
        event(self.db, key, "sent", queue.fingerprint(messages))
        with patch.object(capacity, "capacity", return_value=(1, dict(peak=55, free=30))):
            self.assertEqual(rolling.run(self.db, self.home, 30), "reconciliation_required")
        pending = queue.pending_local(self.db)[0]
        sent = pending["send_event"]
        with self.assertRaises(ValueError):
            queue.close_unanswered(self.db, key, sent + 1, "wrong")
        args = ["discovery", "reconcile", key, "--live", "--no-receipt-event", str(sent), "--reason",
                "isolated fixture, request ended without a usable reply"]
        with patch("sys.argv", args), patch.object(cli, "register"), patch.object(
            cli, "ROOT", self.home.parent
        ), patch.object(cli.os, "umask"):
            cli.main()
            with self.assertRaises(ValueError):
                cli.main()
        self.assertFalse(queue.pending_local(self.db))
        cycle.plan(self.db, self.src)
        self.assertNotIn(key, planner.queued(self.db))
        self.assertTrue(cycle.ready(self.db, self.src, 4, None))
        self.assertEqual(tuple(self.db.execute("SELECT state,attempts FROM jobs WHERE id=?", (key,)).fetchone()),
                         ("no_receipt", 1))

    def test_changed_verifier_preserves_history_and_isolates_dependents(self):
        from discovery import review

        key = self.publish_seed()
        child = enqueue(self.db, "flat", "sha", "follow", key, 2)
        old = tuple(self.db.execute("SELECT * FROM trusted.reviews").fetchone())
        with patch.object(review, "verifier_digest", return_value="changed"):
            ticket = cycle.issue(self.db, self.home)
            self.assertTrue(ticket["jobs"])
            self.assertNotIn(child, ticket["jobs"])
            self.assertEqual(ticket["decisions"], [])
            self.assertEqual(tuple(self.db.execute("SELECT * FROM trusted.reviews").fetchone()), old)
            self.assertEqual(cycle.summarize(self.db)["states"]["imported"], 1)
            self.assertEqual(planner.pool(self.db, self.home, self.src), {})
            self.assertEqual(self.db.execute("SELECT state FROM jobs WHERE id=?", (child,)).fetchone()[0],
                             "waiting_version")
            _, messages = claim(self.db, self.src, 0, ticket["jobs"][0])
            self.assertFalse(json.loads(messages[-1]["content"])["conditional"])
        review.refresh_versions(self.db, self.home)
        self.assertIn(child, planner.queued(self.db))
        self.assertFalse(self.db.execute("SELECT id FROM version_holds").fetchone())

    def test_changed_rules_do_not_reuse_signed_decision(self):
        from discovery import review

        key = self.f.seed()
        with patch.object(review, "codex", side_effect=fixtures.approved):
            review.review(self.db, self.home, key)
        with patch.object(review, "RULE", "different"), patch.object(review, "codex") as send:
            self.assertEqual(cycle.publish(self.db, self.home, 2), [])
            self.assertFalse(cycle.pending(self.db))
            self.assertEqual(self.db.execute("SELECT id FROM version_holds").fetchone()[0], key)
            self.assertEqual(cycle.summarize(self.db)["nodes"], 0)
            send.assert_not_called()

    def test_missing_sensors_visible_until_recovery(self):
        from discovery import rolling

        missing = dict(peak=None, free=33, errors={"peak": "FileNotFoundError"})
        with patch.object(capacity, "sample", return_value=missing), patch.object(host, "HOME", self.home):
            for _ in range(2):
                self.assertEqual(rolling.run(self.db, self.home, 30), "sensor_unavailable")
            state = host.status(self.db)
            self.assertEqual(state["sensors"]["stop_reason"], "sensor")
            self.assertEqual(state["sensors"]["errors"], missing["errors"])
        self.assertGreater(capacity.capacity(self.db, dict(peak=65, free=30))[0], 0)
        entries = self.db.execute("SELECT event FROM events WHERE id='sensors' ORDER BY rowid")
        self.assertEqual([r[0] for r in entries], ["capacity_blocked", "capacity_restored"])

    def test_unusable_parent_or_anchor_releases_queue_space(self):
        from discovery.queue import block_dependents
        parent = enqueue(self.db, "flat", "sha")
        anchor = enqueue(self.db, "yield", "sha")
        enqueue(self.db, "flat", "sha", "follow", parent, 2)
        contrast = enqueue(self.db, "flat", "sha", "contrast")
        self.db.execute("INSERT INTO contrasts VALUES(?,?,?,?)", (contrast, anchor, "{}", "fixture"))
        self.db.execute("UPDATE jobs SET state='cannot_evaluate' WHERE id=?", (parent,))
        self.db.execute("UPDATE jobs SET state='rolled_back' WHERE id=?", (anchor,))
        block_dependents(self.db)
        self.assertFalse(planner.queued(self.db))
        self.assertEqual(cycle.summarize(self.db)["states"]["blocked_dependency"], 2)

    def test_audit_error_count_survives_event_deduplication(self):
        with patch.object(host, "HOME", self.home), patch("host.freeze", side_effect=PermissionError), patch(
            "host.register"
        ) as register:
            for _ in range(5):
                with self.assertRaises(PermissionError):
                    host.run(self.db, "audit")
            self.assertEqual(register.call_count, 5)
        row = self.db.execute("SELECT role,kind,count FROM failures").fetchone()
        self.assertEqual(tuple(row), ("audit", "PermissionError", 5))
        self.assertEqual(self.db.execute("SELECT count(*) FROM events WHERE event='host_error'").fetchone()[0], 3)

    def test_full_thinking_budget_is_not_output_truncation(self):
        ticket = cycle.issue(self.db, self.home, 1)
        answer = dict(finish="stop", thinking_budget=local.THINKING,
                      usage=dict(completion_tokens_details=dict(reasoning_tokens=local.THINKING)))
        self.db.execute("UPDATE jobs SET state='none',answer=? WHERE id=?", (dump(answer), ticket["jobs"][0]))
        result = capacity.tune(self.db, ticket["ticket"], dict(count=1, quality=1))
        self.assertEqual((result["thinking_budget_hits"], result["truncated"], result["output"]),
                         (1, 0, local.OUTPUT))

    def test_verified_reserve_reuses_options_without_scanning_pool(self):
        options = self.signed_options()
        codes = list(options)[:2]
        planner._store_ranking(self.db, self.home, "fixture", "sha", codes, options)
        with patch.object(planner, "pool", side_effect=AssertionError), patch.object(
            planner, "freeze", return_value=self.src
        ), patch.object(planner, "structured") as send:
            self.assertEqual(planner.top_up(self.db, self.home, self.src), "refilled")
            send.assert_not_called()
        self.assertEqual([r[0] for r in self.db.execute("SELECT signature FROM axes ORDER BY rowid")], codes)

    def test_background_check_does_not_slide_expiration(self):
        from discovery import sources

        data = self.home / "original"
        data.write_bytes(b"source")
        digest = sources.sha(b"source")
        paper = dict(export="original", pdf="original", sha=digest, fingerprint=digest)
        with patch.object(sources, "ROOT", self.home.parent), patch.object(sources, "OUT", self.home), patch(
            "discovery.sources.time.time", return_value=100
        ) as clock:
            sources.verify_files(self.home, paper, "version", True)
            path = self.home / "source-check.json"
            before = path.read_bytes()
            clock.return_value += 7200
            self.assertIsNone(sources.verify_files(self.home, paper, "version"))
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(sources.verify_files(self.home, paper, "version", True), b"source")
            self.assertNotEqual(path.read_bytes(), before)
            data.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "需重建快照"):
                sources.verify_files(self.home, paper, "version")

    def test_pre_send_failure_is_distinct_from_missing_response(self):
        channel = local.Channel()
        with patch.object(local, "headers", return_value={}), patch.object(
            channel, "connect", side_effect=TimeoutError
        ), self.assertRaises(local.Offline):
            local.request("chat/completions", {"model": local.MODEL}, channel)
        with patch.object(local, "headers", return_value={}), patch.object(
            channel, "connect"
        ), patch("http.client.HTTPConnection.request", side_effect=TimeoutError), self.assertRaises(TimeoutError):
            local.request("chat/completions", {"model": local.MODEL}, channel)

    def test_projection_validates_mac_and_snapshot_bytes(self):
        from discovery import sources
        paper = dict(sha="d", fingerprint="f", export="a", pdf="b")
        with patch.object(sources, "ROOT", self.home.parent), patch.object(
            sources, "_atlas", return_value=(paper, [{"label": "original"}])
        ) as load:
            sources._projection(self.home, "s", b"data")
            sources._projection(self.home, "s", b"data")
            load.assert_called_once()
            path = self.home / "source-view.json"
            record = json.loads(path.read_bytes())
            record["body"]["rows"][0]["label"] = "bad"
            path.write_text(dump(record))
            _, rows = sources._projection(self.home, "s", b"data")
            self.assertEqual(rows[0]["label"], "original")
            sources._projection(self.home, "s", b"other")
            self.assertEqual(load.call_count, 3)

    def test_installed_audit_does_not_compete_for_worker_or_issue_unused_ticket(self):
        with patch.object(host, "HOME", self.home), patch.object(host, "PLIST", self.home / "agent"), patch.object(
            cycle, "issue"
        ) as issue, cycle.worker(self.home):
            host.PLIST.touch()
            self.assertEqual(host.act(self.db, "audit"), "rolling")
            issue.assert_not_called()
