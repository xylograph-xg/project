import copy
import json
import tempfile
import unittest
from pathlib import Path

import pymupdf
from jsonschema import ValidationError

from chemevidence.core import Library, compare, digest, validate
from chemevidence.spec import MD, ROOT


class Methods(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.db = Library(self.root)
        self.addCleanup(self.db.db.close)
        self.c = json.loads((ROOT / "seed/cho-md.json").read_text())
        self.c.update(
            method_id="fixture",
            paper_id="fixture",
            title="software test only",
            doi=None,
        )
        self.c["source_availability"]["si"] = "not_applicable"
        pdf = self.root / "source.pdf"
        quote = "Synthetic fixture for testing the evidence workflow."
        with pymupdf.open() as doc:
            doc.new_page().insert_text((30, 40), quote)
            doc.save(pdf)
        sha = digest(pdf.read_bytes())
        self.c["source_file_hash"] = sha
        self.s = dict(
            source_id="src",
            paper_id="fixture",
            doi=None,
            pdf_hash=sha,
            source_type="main",
        )
        self.db.source(self.s, pdf)
        self.c["evidence"] = [
            dict(
                source_id="src",
                doi=None,
                pdf_hash=sha,
                page=1,
                evidence_id="P001",
                evidence_item_id="one",
                quote=quote,
                section=None,
                locator=None,
                source_type="main",
                status="quoted",
            )
        ]
        self.c["validation_evidence"] = ["one"]
        self.c["field_evidence"] = {k: ["one"] for k in self.c["field_evidence"]}
        for v in [*self.c["parameters"].values(), *self.c["calculated_properties"]]:
            if v["evidence_refs"]:
                v["evidence_refs"] = ["one"]

    def test_model_budget_and_resume(self):
        from unittest.mock import Mock
        from chemevidence.extract import extract

        client = Mock()
        client.document_turn.return_value = dict(
            state="answered", answer="[]", model="fixture", id="fixture"
        )
        self.assertFalse(extract(self.db, "src", 0)["dispatch"])
        with self.assertRaises(ValueError):
            extract(self.db, "src", 0, True, client)
        a = extract(self.db, "src", 1, True, client)
        self.assertEqual(a, extract(self.db, "src", 1, True, client))
        self.assertEqual(client.document_turn.call_count, 1)
        self.db.source(self.s | {"source_id": "second"}, self.root / "source.pdf")
        with self.assertRaises(ValueError):
            extract(self.db, "second", 1, True, client)
        client.document_turn.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            extract(self.db, "second", 2, True, client)
        self.assertFalse(
            extract(self.db, "second", 2, True, client)["dispatched_again"]
        )
        with self.db.db:
            self.db.db.execute(
                "UPDATE extraction SET receipt=? WHERE key=?",
                (json.dumps(dict(state="answered", answer="[{}]")), a["key"]),
            )
        with self.assertRaises(ValidationError):
            extract(self.db, "src", 1, True, client)

    def test_schema(self):
        validate("card", self.c)
        for change in [
            {"method_category": "tda"},
            {"source_file_hash": "bad"},
            {"parameters": {}},
            {"extra": 1},
        ]:
            with self.subTest(change=change), self.assertRaises(ValidationError):
                validate("card", self.c | change)
        for p in (ROOT / "schemas").glob("*.json"):
            self.assertIn("$schema", json.loads(p.read_text()))

    def test_source_and_page(self):
        for field, value in [
            ("page", 0),
            ("page", 2),
            ("evidence_id", "P002"),
            ("quote", "invented sentence not on the page"),
            ("doi", "10.1000/example"),
            ("source_type", "si"),
        ]:
            c = copy.deepcopy(self.c)
            c["evidence"][0][field] = value
            with (
                self.subTest(field=field),
                self.assertRaises((ValueError, ValidationError)),
            ):
                self.db.save(c)
        c = copy.deepcopy(self.c)
        c["validation_evidence"] = ["unknown"]
        with self.assertRaises(ValueError):
            self.db.save(c)
        (self.db.assets / self.s["pdf_hash"]).write_text("corrupted")
        with self.assertRaises(ValueError):
            self.db.save(self.c)

    def test_revision_review_export(self):
        self.assertEqual(self.db.save(self.c), 1)
        self.assertEqual(self.db.save(self.c), 1)
        self.db.review("fixture", 1, "checked", "unit test", "verified fixture")
        pack = self.db.package("fixture")
        validate("package", pack)
        self.assertEqual(pack["consumer"], "MDWorkbench")
        self.assertEqual(pack["parameters"], self.c["parameters"])
        self.assertTrue(pack["assessment"]["missing_parameters"])
        with self.assertRaises(ValueError):
            self.db.package("fixture", True)
        with self.assertRaises(ValueError):
            self.db.review("fixture", 1, "approved", "x", "x")
        c = self.c | {"resources": "estimated CPU"}
        with self.assertRaises(ValueError):
            self.db.save(c)
        self.db.save(c, 1)
        self.assertTrue(
            any("estimated CPU" in line for line in self.db.diff("fixture", 1, 2))
        )
        with self.assertRaises(ValueError):
            self.db.review("fixture", 1, "rejected", "x", "x")
        self.db.review("fixture", 2, "rejected", "reviewer", "bad input")
        with self.assertRaises(ValueError):
            self.db.package("fixture")

    def test_absent_material(self):
        c = self.c | dict(
            source_file_hash=None,
            source_availability=dict(
                main="unavailable", si="unknown", note="仅有元数据"
            ),
            evidence=[],
            validation_evidence=[],
            field_evidence={},
            calculated_properties=[],
            parameters={
                k: dict(value=None, status="missing", evidence_refs=[], rationale=None)
                for k in MD
            },
        )
        self.db.save(c)
        with self.assertRaises(ValueError):
            self.db.package("fixture")

    def test_comparison(self):
        c = copy.deepcopy(self.c)
        c["calculated_properties"][0]["definition"] = (
            "density at a different temperature"
        )
        self.assertEqual(compare(self.c, c, "density")["status"], "不可直接比较")
        self.assertEqual(compare(self.c, self.c, "density")["status"], "信息缺失")
        c = copy.deepcopy(self.c)
        c["parameters"]["temperature"]["value"] = "100 K"
        self.assertEqual(compare(self.c, c, "density")["status"], "条件部分相同")

    def test_benchmark_freeze_result_and_approval(self):
        c = self.c
        for k in MD:
            c["parameters"][k] = dict(
                value="test value",
                status="reported",
                rationale=None,
                evidence_refs=["one"],
            )
        c.update(
            resources="test CPU",
            software_version="fixture version",
            structure_hash=self.s["pdf_hash"],
            raw_data_hash=self.s["pdf_hash"],
        )
        c["field_evidence"]["software_version"] = ["one"]
        self.db.save(c)
        b = json.loads((ROOT / "seed/benchmark-aizawa.json").read_text())
        b.update(
            benchmark_id="b",
            method_id="fixture",
            reference_value=1.0,
            tolerance=0.01,
            reference_unit="g/cm3",
            target_property="density",
            molecular_system=c["target_system"],
            input_structure=c["structure_hash"],
            reference_source=dict(
                kind="analytical", citation="synthetic test", evidence_item_id=None
            ),
            required_software=["NAMD fixture version"],
            expected_outputs=["density"],
        )
        self.db.benchmark(b)
        with self.assertRaises(ValueError):
            self.db.benchmark(b | {"tolerance": 100})
        out = dict(
            method_id="fixture",
            method_revision=1,
            system=c["target_system"],
            structure_hash=c["structure_hash"],
            property="density",
            unit="g/cm3",
            value=1.0,
            software=["NAMD fixture version"],
            outputs=["density"],
        )
        f = self.root / "out.json"
        f.write_text(json.dumps(out))
        result = out | dict(
            output_hash=self.db.asset(f),
            engine_log_hash=c["raw_data_hash"],
            physical_check="passed",
            physical_basis="test",
            reviewer="fixture",
        )
        with self.assertRaises(ValueError):
            self.db.run("b", result | {"unit": "kg/m3"})
        with self.assertRaises(ValueError):
            self.db.run("b", result | {"value": 1.001})
        self.assertTrue(self.db.run("b", result)["matched"])
        self.db.review(
            "fixture", 1, "approved", "simulation", "software gate test only"
        )
        self.assertEqual(
            self.db.package("fixture", True)["validation_status"],
            "SCIENTIFICALLY_APPROVED",
        )
        self.db.run("b", result | {"physical_check": "failed"})
        with self.assertRaises(ValueError):
            self.db.package("fixture", True)
