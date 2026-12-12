import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from counting_budget import evaluate
import research_control as ctrl
import research_pool as pool
import science_gate as gate


class ScienceTests(unittest.TestCase):
    def test_counts_remain_model_specific(self):
        identical = dict(model="independent-poisson", means0=[.01, .02], means1=[.01, .02],
                         preparations=1000000)
        self.assertEqual(evaluate(identical)["bayesErrorLowerBound"], .5)
        changed = dict(identical, means1=[.02, .01])
        self.assertLess(evaluate(changed)["bayesErrorLowerBound"], .5)
        reference = evaluate(dict(model="fixed-label", labels=259, cut=230, null=.85,
                                  alternative=.909282046711, tail="upper"))
        self.assertLess(reference["size"], .05)
        self.assertGreaterEqual(reference["power"], .9)

    def test_protocol_outside_calibration_or_underpowered(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctrl.atomic(root / "measurement", b"synthetic calibration")
            prior = dict(observable="门响应", units="1", source="measurement",
                         sha256=ctrl.digest(root / "measurement"), calibratedRange=[0, 1],
                         requiredRange=[.1, .9])
            design = dict(model="fixed-label", labels=259, cut=230, null=.85,
                          alternative=.909282046711, tail="upper")
            protocol = dict(calibrations=[prior], scenarios=[dict(perturbation="标定端点", design=design)],
                            maxFalsePositive=.05, minPower=.90)
            def passes():
                path = root / "protocol.json"
                ctrl.save(path, protocol)
                return gate.protocol_supported(root, {"protocolSha256": ctrl.digest(path)})
            self.assertTrue(passes())
            prior["requiredRange"] = [0, 2]
            self.assertFalse(passes())
            prior["requiredRange"] = [0, 1]
            design["alternative"] = .85
            self.assertFalse(passes())

    def test_witness_must_lie_in_nonnegative_domain(self):
        certificate = dict(kind="rational-witness", variables=["x"], point={"x":"-1"},
                           checks=[dict(expression="x*x", relation="ge")])
        self.assertFalse(gate.check_certificate(certificate))
        certificate["point"]["x"] = "0"
        self.assertTrue(gate.check_certificate(certificate))

    def test_quantifiers(self):
        certificate = dict(kind="rational-witness", variables=["x"], point={"x": "1/3"},
                           checks=[dict(expression="3*x-1", relation="eq")])
        self.assertTrue(gate.check_certificate(certificate))
        certificate["kind"] = "orthant-polynomial"
        self.assertFalse(gate.check_certificate(certificate))
        certificate["checks"] = [dict(expression="(x+1)**2-x**2", relation="ge")]
        self.assertTrue(gate.check_certificate(certificate))

    def test_release_requires_review_and_invalidates_dependents(self):
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            parent = dict(id="任务 5", workdir="w", result="w/result", receipt="w/final", session="s")
            for path in ("w/result", "w/final", "w/verify.py"):
                ctrl.atomic(batch / path, b"delivery")
            delivery = ctrl.evidence(batch, parent)
            ctrl.save(delivery, dict(status="accepted", id=parent["id"], session="s", files={
                p: ctrl.digest(batch / p) for p in ("w/result", "w/final", "w/verify.py")}))
            root = batch / "science-reviews" / "任务-5"
            cert = dict(statement="一项命题", domain="非负域", kind="orthant-polynomial",
                        variables=["x"], checks=[dict(expression="2*x", relation="ge")])
            ctrl.save(root / "certificate.json", cert)
            review = {k: "边界-" + k for k in ("reviewer", "certificateCorrespondence", "physicalPriors",
                      "stability", "operatorFeasibility", "noiseBudget", "complexity")}
            review.update(id=parent["id"], decision="approve-model-claim", claim=cert["statement"],
                          scope=cert["domain"], imports={}, quantifier="forall", delivery=ctrl.digest(delivery),
                          certificateSha256=ctrl.digest(root / "certificate.json"))
            ctrl.save(root / "review.json", review)
            child = dict(id="任务 6", question="缩小允许域", novelty_delta="独立读出", inputs={},
                         lemma_refs=["Lemma-A1"], depends_on=[parent["id"]])
            jobs = {j["id"]: j for j in [parent, child]}
            self.assertIsNone(gate.admission(batch, child, jobs))
            material = [child["id"], child["question"], child["novelty_delta"],
                        {"Lemma-A1": ctrl.digest(gate.MODULES["Lemma-A1"])},
                        {parent["id"]: gate.reviewed(batch, parent)}]
            ctrl.save(batch / "science-admissions/任务-6.json", dict(decision="advance", nearestResult="A1",
                      physicalDifference="新标定", fingerprint=gate.fingerprint(material)))
            self.assertIn("非负域", gate.admission(batch, child, jobs))
            child.update(dispatchApproved=True, researchLine="shared", queued=True, workdir="w6",
                         effort="high", dispatch="w6/prompt.txt", events="w6/events.jsonl",
                         receipt="w6/final", result="w6/result", resumeSession="stale")
            ctrl.save(batch / "research-policy.json", dict(scienceMode="reviewed", coreLines=[],
                      verifyPython="python"))
            with patch("research_pool.subprocess.Popen") as runner, patch("drain.identity", return_value="pid"):
                runner.return_value.pid = 42
                pool.tick(batch, list(jobs.values()), "stub", lambda p: "", lambda b,j: None, lambda b,j: False)
                runner.assert_called_once()
            spec = ctrl.read(batch / "supervised/任务-6/spec.json")
            self.assertNotIn("resumeSession", spec)
            self.assertEqual(spec["contextMode"], "clean")
            baseline = (batch / "w6/baseline_summary.md").read_text()
            self.assertIn("非负域", baseline)
            self.assertNotIn("delivery", baseline)
            for field in ("physicalPriors", "stability", "operatorFeasibility", "noiseBudget", "complexity"):
                self.assertIn(review[field], baseline)
            self.assertIn(ctrl.digest(root / "review.json"), baseline)
            self.assertIn("主控立项线索（待独立核对）　A1", baseline)
            self.assertIn("拟检验的差异　新标定", baseline)
            child["question"] = "改题"
            self.assertIsNone(gate.admission(batch, child, jobs))
            child["question"] = material[1]
            self.assertTrue(gate.refresh_graph(batch, list(jobs.values()))["claims"])
            ctrl.atomic(batch / "w/result", b"version 2")
            self.assertIsNone(gate.admission(batch, child, jobs))
            self.assertFalse(gate.refresh_graph(batch, list(jobs.values()))["claims"])

    def test_frozen_pool_collects_without_polling_workers_or_extending(self):
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            ctrl.save(batch / "research-policy.json", {"scienceMode": "freeze"})
            jobs = [dict(id="任务 1", supervised=True, queued=True, dispatchApproved=True)]
            with patch.object(ctrl, "collect_hourly") as collect, patch.object(pool, "launch") as launch:
                pool.tick(batch, jobs, "stub", lambda p: "", lambda b,j: None, lambda b,j: False)
                collect.assert_called_once()
                launch.assert_not_called()
            self.assertEqual(len(jobs), 1)
            self.assertFalse(jobs[0]["queued"])
