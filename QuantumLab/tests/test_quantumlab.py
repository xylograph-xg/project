import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quantumlab import workflow
from quantumlab.report import FACTORS
from quantumlab.structure import geometry
from quantumlab.units import convert


class ScientificSemantics(unittest.TestCase):
    def test_charge_spin_coordinates(self):
        for symbol, q, m in [("H", 0, 1), ("H", 1, 1), ("X", 0, 1), ("He", 0, 4)]:
            with self.subTest(symbol=symbol, q=q, m=m), self.assertRaises(ValueError):
                geometry([symbol], [[0, 0, 0]], q, m)
        self.assertEqual(geometry(["H"], [[0, 0, 0]], 0, 2)["multiplicity"], 2)

    def test_units(self):
        self.assertAlmostEqual(convert(1, "eV", "nm")["value"], 1239.841984, places=5)
        self.assertAlmostEqual(convert(1, "e a0", "Debye")["value"], 2.541746, places=5)
        for unit in ("nm", *FACTORS):
            self.assertAlmostEqual(
                convert(convert(1, "Eh", unit)["value"], unit, "Eh")["value"], 1
            )
        with self.assertRaises(ValueError):
            convert(-1, "eV", "nm")
        with self.assertRaises(ValueError):
            convert(1, "Debye", "eV")

    def test_real_cache_and_recovery(self):
        workflow.DATA.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=workflow.DATA) as directory:
            root = Path(directory)
            with patch.object(workflow, "DATA", root):
                (root / "h2.xyz").write_text("2\nangstrom\nH 0 0 0\nH 0 0 0.74\n")
                cfg = dict(
                    inputs=[dict(file="h2.xyz", charge=0, multiplicity=1)],
                    steps=[dict(id="scf", kind="ground", profile="hf")],
                )
                config = root / "test.json"

                def run():
                    config.write_text(json.dumps(cfg))
                    batch, ok = workflow.run(config)
                    row = json.loads((batch / "manifest.json").read_text())[0]
                    return batch, ok, row

                batch, ok, row = run()
                self.assertTrue(ok, row)
                folder = batch / row["result"]
                raw = json.loads((folder / "raw.json").read_text())
                self.assertAlmostEqual(raw["e_tot"], -1.1167593074, places=7)
                self.assertTrue(run()[2]["cached"])
                # Corrupt only the isolated test artifact; intact-cache check must repair it.
                (folder / "report.json").write_text("{}")
                self.assertFalse(run()[2]["cached"])
                cfg["steps"][0]["override"] = {"basis_set": "6-31g"}
                batch, ok, new = run()
                self.assertTrue(ok, new)
                self.assertFalse(new["cached"])
                self.assertNotEqual(new["result"], row["result"])
                cfg["limits"] = {"max_ao": 1}
                self.assertFalse(run()[1])
                del cfg["limits"]
                self.assertTrue(run()[2]["cached"])


if __name__ == "__main__":
    unittest.main()
