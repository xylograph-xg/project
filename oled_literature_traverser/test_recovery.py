import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
import run as app


class DownloadRecovery(unittest.TestCase):
    def test_publish_only_after_complete_response(self):
        pdf = b"%PDF-1.4\nfixture\n%%EOF\n"
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "paper.pdf"
            output.write_bytes(pdf)
            response = MagicMock()
            response.__enter__.return_value = response
            response.headers = {"Content-Type": "application/pdf"}
            def interrupted():
                yield b"%PDF-1.4"
                raise requests.ConnectionError("interrupted")

            with patch("run.polite_get", return_value=response):
                for chunks in (interrupted(), [b"<html>Login</html>"], [pdf[:-6]], []):
                    response.iter_content.return_value = chunks
                    self.assertFalse(app.download_pdf("unused", output))
                    self.assertEqual(output.read_bytes(), pdf)
                    self.assertEqual(list(output.parent.iterdir()), [output])
                response.headers["Content-Length"] = str(len(pdf) + 1)
                response.iter_content.return_value = [pdf]
                self.assertFalse(app.download_pdf("unused", output))
                response.headers["Content-Length"] = str(len(pdf))
                self.assertTrue(app.download_pdf("unused", output))

    def test_resume_partial_csv_and_follow_child_once(self):
        with tempfile.TemporaryDirectory() as folder, sqlite3.connect(":memory:") as checkpoints:
            root = Path(folder)
            paths = {name: root / getattr(app, name).name for name in
                     ("VISITED_CSV", "DISCOVERED_CSV", "INSTITUTION_QUEUE", "FAILED_QUEUE")}
            calls = []
            def process(doi, depth, parent, rows):
                calls.append(doi)
                rows[app.VISITED_CSV].append({"doi": doi, "title": "含逗号,换行\n标题"})
                return ["10.1/child"] if parent is None else []

            def interrupted(appends):
                _, text = appends[app.VISITED_CSV.name]
                app.VISITED_CSV.write_bytes(text.encode("utf-8")[:-5])
                raise KeyboardInterrupt

            with patch.multiple(app, **paths), patch.object(app, "read_seed_dois", return_value=["10.1/seed"]), \
                 patch.object(app, "log"), patch.object(app, "process_one", side_effect=process):
                with patch.object(app, "publish_rows", side_effect=interrupted), self.assertRaises(KeyboardInterrupt):
                    app.run(checkpoints)
                partial = app.VISITED_CSV.read_bytes()
                app.VISITED_CSV.write_bytes(b"foreign edit")
                with self.assertRaisesRegex(RuntimeError, "断点"):
                    app.run(checkpoints)
                self.assertEqual(app.VISITED_CSV.read_bytes(), b"foreign edit")
                app.VISITED_CSV.write_bytes(partial)
                self.assertEqual(app.run(checkpoints), 0)
                self.assertEqual(calls, ["10.1/seed", "10.1/child"])
                with app.VISITED_CSV.open(encoding="utf-8-sig", newline="") as output:
                    self.assertEqual([r["doi"] for r in csv.DictReader(output)], calls)
                self.assertFalse(checkpoints.execute("SELECT * FROM traversal").fetchall())
