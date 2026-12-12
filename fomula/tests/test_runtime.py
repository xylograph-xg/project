"""Exercise the CLI and its failure boundaries without modifying published results."""
import fcntl
import gzip
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import build
from atlas_common import ROOT, digest, fingerprint
from atlas.index import compact, projections
from families import signature
from inference_graph import load_receipts, research_python, run_checker
from study import new_expression_count
from trust import query_view


class IsolatedOutput(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.out = Path(workspace.name)
        self.env = dict(os.environ, FOMULA_OUT=str(self.out), REASONING_PYTHON=str(self.out/"absent"))

    def test_atomic_write_failure_cleans_stage(self):
        path = self.out/"snapshot"
        build.write(path, b"original")
        for method in ("fsync", "replace"):
            with patch("atlas.release.os."+method, side_effect=OSError(method)), self.assertRaises(OSError):
                build.write(path, b"changed")
            self.assertEqual(path.read_bytes(), b"original")
            self.assertEqual(list(self.out.iterdir()), [path])

    def test_cli_waits_for_build_lock(self):
        with (self.out/".build.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with subprocess.Popen([sys.executable, ROOT/"build.py", "--corpus", self.out],
                                  env=self.env, stderr=subprocess.PIPE, text=True) as child:
                try:
                    with self.assertRaises(subprocess.TimeoutExpired):
                        child.wait(timeout=0.3)
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)
                self.assertIn("没有单篇导出", child.communicate(timeout=5)[1])
                self.assertEqual(child.returncode, 1)

    def test_incremental_refresh_and_invalidation(self):
        with patch.object(build, "OUT", self.out):
            pdf = self.out/"paper 1.pdf"
            pdf.touch()
            file = self.out/"paper.json"
            paper = dict(pdf=build.link(pdf), sha="a", fingerprint="hash", export="paper.json")
            cached = (paper, [])
            self.assertTrue(build.reuse_export(cached, file, "hash", ("", "doi", "", "a")))
            self.assertEqual(paper["doi"], "doi")
            self.assertFalse(build.reuse_export(cached, file, "changed", None))
            pdf.unlink()
            self.assertFalse(build.reuse_export(cached, file, "hash", None))

    def test_signature_index_matches_legacy_count(self):
        expressions = ["y_i=x_i", "y_j=x_j", "y_k=2x_k", "y_l=2x_l"]
        (self.out/"p.json").write_bytes(compact(dict(paper_id="p", export_schema_version=3,
            formulas=[dict(kind="equation", latex=x) for x in expressions])))
        original = dict(rows=[dict(latex=expressions[0])], papers={})
        indexed = dict(expressions=[fingerprint(signature(expressions[0])[0])], papers={})
        for snapshot in (original, indexed):
            self.assertEqual(new_expression_count(snapshot, self.out), 1)

    def test_cli_index_replay_corruption_and_engine_gate(self):
        graph = dict(topics={}, methods={}, anchors={"a":dict(record="r", family="f")},
                     relations={"e":dict(inputs=["a"],output="a",available=True)},
                     routes={"t":dict(id="t",steps=["e"],available=True)}, unavailable={},
                     method_of={}, unassigned=[])
        data = dict(knowledge=graph, rows=[dict(id="r",paper="p",visual_review_required=True)],
                    papers={"p":{"fingerprint":"v"}}, families=[], models=[],
                    inference=dict(signatures={}, claims={"c":{"premises":{}, "engine_lock":{}}}))
        raw = compact(data)
        sha = digest(raw)
        path = self.out/(sha+".json.gz")
        path.write_bytes(gzip.compress(raw))
        cache = projections(data, set())
        for name, blob in cache.items():
            (self.out/name).write_bytes(blob)
        index = dict(data_sha256=sha, current_snapshot=path.name,
                     projections=dict(snapshot=sha, gzip_sha256=digest(path.read_bytes()),
                                      **{name:digest(blob) for name,blob in cache.items()}))
        (self.out/"reverse-index.json").write_bytes(compact(index))

        def cli(*args, code=0):
            p = subprocess.run([sys.executable, ROOT/"study.py", *args], env=self.env,
                               capture_output=True, text=True, timeout=5)
            self.assertEqual(p.returncode, code, p.stderr)
            return p

        for flags in ([], ["--include-unverified"]):
            fast = cli("route", "t", *flags)
            self.assertEqual(fast.stderr, "")
            self.assertEqual(fast.stdout, cli("route","t", *flags, "--snapshot",path).stdout)
            self.assertEqual(json.loads(fast.stdout)["route"]["available"], bool(flags))
        physics = cli("physics")
        self.assertIn("engine_lock.py", physics.stderr)
        self.assertFalse(json.loads(physics.stdout)["claims"])
        (self.out/"lookup.json.gz").write_bytes(b"interrupted")
        self.assertEqual(cli("list").stdout, cli("list","--snapshot",path).stdout)
        self.assertIn("查询失败", cli("route","bad",code=1).stderr)
        path.write_bytes(gzip.compress(raw+b" "))
        self.assertIn("指纹不一致", cli("list",code=1).stderr)

    def test_bad_receipts_are_independent(self):
        for folder in ("derived-claims", "lemma-cards"):
            (self.out/folder).mkdir()
        (self.out/"derived-claims/bad.json").write_text('{"premises":{"p":"v"}}')
        (self.out/"lemma-cards/broken.json").write_text("{")
        card = dict(premises={"p":"v"}, quantities=["a"], assumptions=[], id="ok",
                    solver="solver.py", solver_sha256=digest(b"test"))
        (self.out/"solver.py").write_bytes(b"test")
        for name in ("ok", "wrong"):
            (self.out/f"lemma-cards/{name}.json").write_bytes(compact(card))
        unavailable = {}
        with redirect_stderr(io.StringIO()):
            claims, lemmas = load_receipts(self.out, {"p":dict(record="r",fingerprint="v")}, {}, unavailable)
        self.assertEqual(claims, {})
        self.assertEqual(list(lemmas), ["ok"])
        self.assertEqual(set(unavailable), {"bad","broken","wrong"})


class Boundaries(unittest.TestCase):
    def test_views_own_nested_data(self):
        data = dict(knowledge={"topics":{"t":[]}}, rows=[dict(id="r",notes=[])])
        for include in (False, True):
            view = query_view(data, include)
            view["rows"][0]["notes"].append("changed")
            view["knowledge"]["topics"]["t"].append("changed")
            self.assertEqual(data["rows"][0]["notes"], [])
            self.assertEqual(data["knowledge"]["topics"]["t"], [])

    def test_worker_diagnostics(self):
        for exc, text in ((subprocess.CalledProcessError(1, "check", stderr=b"missing module"), "missing module"),
                          (subprocess.TimeoutExpired("check", 2), "timed out")):
            errors = io.StringIO()
            with patch("subprocess.run", side_effect=exc) as run, redirect_stderr(errors):
                self.assertIsNone(run_checker(Path("check"), 2))
                self.assertEqual(run.call_args.kwargs["timeout"], 2)
            self.assertIn(text, errors.getvalue())

    def test_timeout_is_local_to_one_request(self):
        script = """
import atlas.math_binding as worker, time
worker.FORMULA_SECONDS = 0.1
def bind(latex):
    if latex == "slow":
        time.sleep(2)
    return {"passed": True}
worker.bind = bind
worker.main()
"""
        batch = dict(slow=dict(latex="slow"), fast=dict(latex="fast"))
        raw = subprocess.check_output([research_python(), "-c", script], cwd=ROOT,
                                      input=compact(batch), timeout=10)
        checks = json.loads(raw)
        self.assertIn("超时", checks["slow"]["reason"])
        self.assertTrue(checks["fast"]["passed"])

    def test_binding_batch_boundaries(self):
        def request(latex, expr="x"):
            return dict(latex=latex, spec=dict(inputs=["x"],output="z",sympy_expr=expr),
                        aliases={"x":"x","z":"z"}, dimensions={"x":"s","z":"s"})
        batch = dict(zero=request("z=x-x","x-x"), singular=request("z=x/(x-x)","x/(x-x)"),
                     missing=request("z="), fraction=request(r"z=\frac{x}"),
                     large=request("z="+"x"*300), ok=request("z=x"))
        raw = subprocess.check_output([research_python(), ROOT/"atlas/math_binding.py"], input=compact(batch), timeout=10)
        checks = json.loads(raw)
        self.assertEqual([k for k,v in checks.items() if v["passed"]], ["ok"])
        self.assertIn("恒为零", checks["zero"]["reason"])
        self.assertIn("分母", checks["singular"]["reason"])
        self.assertIn("operand", checks["missing"]["reason"])
        self.assertIn("denominator", checks["fraction"]["reason"])
