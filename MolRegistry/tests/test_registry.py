"""Regression cases where chemical identity or provenance could be lost."""

import json
from pathlib import Path
import tempfile
import unittest

from rdkit import Chem
from rdkit.Chem import AllChem

from molregistry.cli import resolve
from molregistry.conform import generate
from molregistry.ingest import ingest, add_property
from molregistry.seed import seed
from molregistry.store import Registry
from molregistry.trajectory import import_md


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.r = Registry(self.base / "library")
        self.addCleanup(self.r.db.close)

    def load(self, name, data):
        path = self.base / name
        path.write_text(data, encoding="utf-8")
        with self.r.db:
            return ingest(self.r, path)

    def test_graphs_and_conflicts(self):
        # Includes protomers, redox, isotopes, stereoisomers and InChI-normalized tautomers.
        smiles = [
            "CCO",
            "OCC",
            "CC[OH2+]",
            "C[CH]O",
            "[13CH3]CO",
            "C[C@H](O)F",
            "C[C@@H](O)F",
            "Oc1ccccn1",
            "O=c1cccc[nH]1",
            "C/C=C/C",
            "C/C=C\\C",
        ]
        raw = json.dumps(
            [dict(name="sample", smiles=s, external_id="sample") for s in smiles]
        )
        ids = [r["molecule_id"] for r in self.load("data.json", raw)]
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(len(set(ids)), len(smiles) - 1)
        self.assertEqual(ids, [r["molecule_id"] for r in self.load("data.json", raw)])
        with self.assertRaises(ValueError):
            resolve(self.r.db, "sample")
        pending = self.load(
            "bad.jsonl", '{"smiles":"CN(=O)=O"}\n{\n{"name":"unknown"}\n'
        )
        for item in pending:
            self.assertIsNone(
                self.r.db.execute(
                    "SELECT graph_key FROM molecules WHERE molecule_id=?",
                    (item["molecule_id"],),
                ).fetchone()[0]
            )

    def test_format_and_geometry(self):
        mol = Chem.AddHs(Chem.MolFromSmiles("CCO"))
        AllChem.EmbedMolecule(mol, randomSeed=42)
        for fmt, content in [
            ("smi", "CCO ethanol"),
            ("json", '{"smiles":"CCO"}'),
            ("csv", "name,smiles\nethanol,CCO\n"),
            ("sdf", Chem.MolToMolBlock(mol) + "$$$$\n"),
            ("mol", Chem.MolToMolBlock(mol)),
        ]:
            result = self.load("ethanol." + fmt, content)
            self.assertEqual(resolve(self.r.db, "ethanol"), result[0]["molecule_id"])
        self.load("coordinates.xyz", Chem.MolToXYZBlock(mol))
        self.load("coordinates.pdb", Chem.MolToPDBBlock(mol))
        self.assertEqual(
            2,
            self.r.db.execute(
                "SELECT count(*) FROM molecules WHERE graph_key IS NULL"
            ).fetchone()[0],
        )
        self.assertEqual(
            4, self.r.db.execute("SELECT count(*) FROM geometries").fetchone()[0]
        )
        water = "@<TRIPOS>MOLECULE\nwater\n3 2 0 0 0\nSMALL\nUSER_CHARGES\n\n@<TRIPOS>ATOM\n1 O1 0 0 0 O.3 1 HOH -0.8\n2 H1 0.957 0 0 H 1 HOH 0.4\n3 H2 -0.24 0.927 0 H 1 HOH 0.4\n@<TRIPOS>BOND\n1 1 2 1\n2 1 3 1\n"
        m = self.load("water.mol2", water)[0]
        self.assertEqual(
            "H2O",
            self.r.db.execute(
                "SELECT formula FROM molecules WHERE molecule_id=?", (m["molecule_id"],)
            ).fetchone()[0],
        )
        mid = resolve(self.r.db, "ethanol")
        self.r.db.execute(
            "UPDATE molecules SET status='CHECKED' WHERE molecule_id=?", (mid,)
        )
        with self.r.db:
            out = import_md(
                self.r,
                mid,
                self.base / "ethanol.sdf",
                "test fixture",
                "synthetic MD import test",
                "1",
            )
        self.assertEqual(1, out["frames"])

    def test_seed_conformer_and_restore(self):
        with self.r.db:
            data = seed(self.r)
            self.assertEqual(14, sum(r["status"] == "CHECKED" for r in data))
            mid = resolve(self.r.db, "BPhen")
            self.assertEqual(
                "PAUSED", generate(self.r, mid, None, None, 1, 2, 0.5, 500)["status"]
            )
            self.assertEqual(
                "UNSUPPORTED",
                generate(self.r, resolve(self.r.db, "DABNA-1"), 0, 1, 1, 2, 0.5, 500)[
                    "status"
                ],
            )
            c = generate(self.r, mid, 0, 1, 3, 42, 0.5, 500)
            self.assertEqual("DONE", c["status"])
            self.assertLessEqual(c["detail"]["retained"], 3)
            source = self.r.source("fixture", self.r.put(b"fixture"))
            row = dict(
                name="test",
                value=1,
                unit="eV",
                kind="calculated",
                conditions={"phase": "gas"},
                locator="fixture",
            )
            for state in ["S1", "T1", "T1"]:
                add_property(self.r, mid, source, row | dict(state=state))
            self.assertEqual(
                2, self.r.db.execute("SELECT count(*) FROM properties").fetchone()[0]
            )
        self.r.snapshot(self.base / "backup")
        saved = Registry(self.base / "backup")
        self.addCleanup(saved.db.close)
        saved.snapshot(self.base / "restored")
        copy = Registry(self.base / "restored")
        self.addCleanup(copy.db.close)
        self.assertEqual(mid, resolve(copy.db, "BPhen"))
        obj = copy.db.execute("SELECT path FROM files LIMIT 1").fetchone()[0]
        (copy.root / obj).write_bytes(b"damaged")
        with self.assertRaises(ValueError):
            copy.verify()
        self.r.verify()
