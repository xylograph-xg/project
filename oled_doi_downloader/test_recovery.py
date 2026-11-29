import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests
import download_by_doi as app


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

            with patch("download_by_doi.requests.get", return_value=response):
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

    def test_existing_manual_queue_deduplicates_doi_on_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "queue.jsonl"
            with patch.object(app, "QUEUE_FILE", path):
                app.queue_for_institution({}, "10.1/a")
                app.queue_for_institution({}, "10.1/A")
                self.assertEqual(json.loads(path.read_text())["doi"], "10.1/a")
