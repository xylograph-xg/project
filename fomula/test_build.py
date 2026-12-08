import json
import tempfile
import unittest
from pathlib import Path

from build import approved_formulas, research_inventory, review_key


class ExportContract(unittest.TestCase):
    def test_review_is_bound_to_exact_formula_and_crop(self):
        item = dict(paper_id="p", source_batch="b", pdf_page=1, latex="a=b", crop_path="crop")
        doc = dict(training_formulas=[item], training_review_sha256="a"*64, training_status="has_verified_latex")
        approved = approved_formulas(doc)
        self.assertIn(review_key(item), approved)
        for field in item:
            self.assertNotIn(review_key(dict(item, **{field: "changed"})), approved)
        self.assertFalse(approved_formulas(dict(doc, training_review_sha256=None)))

    def test_missing_and_disagreeing_example(self):
        with tempfile.TemporaryDirectory() as temp:
            index = Path(temp) / "reverse-index.json"
            check = dict(route="r", file="checks.json", field="w", quantity="weight")
            index.write_text(json.dumps(dict(items=[dict(path="checks.json")], example_checks=[check])))
            routes = {"r":{"example":{"expected":{"weight":{"value": 0.5}}}}}
            self.assertEqual(research_inventory(index, routes)["missing"], ["checks.json"])
            result = index.parent / "checks.json"
            result.write_text('{"w":"1/2"}')
            self.assertFalse(research_inventory(index, routes)["missing"])
            result.write_text('{"w":"2/3"}')
            with self.assertRaisesRegex(ValueError, "不一致"):
                research_inventory(index, routes)
