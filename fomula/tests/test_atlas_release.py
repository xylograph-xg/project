import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atlas.release import publish


class AtlasRelease(unittest.TestCase):
    def test_interruption_keeps_previous_pair_and_retry_publishes_both(self):
        old = {"index.html": b"old page", "reverse-index.json": b"old index"}
        new = {name: value.replace(b"old", b"new") for name, value in old.items()}
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for name, value in old.items():
                (out / name).write_bytes(value)
            replace = os.replace

            def interrupt(src, dst):
                if dst == out / ".atlas-current" and dst.is_symlink():
                    raise OSError("interrupted before switch")
                replace(src, dst)

            with patch("atlas.release.os.replace", side_effect=interrupt), self.assertRaises(OSError):
                publish(out, new)
            self.assertEqual({name: (out / name).read_bytes() for name in old}, old)
            publish(out, new)
            self.assertEqual({name: (out / name).read_bytes() for name in new}, new)
            prior_page = (out / "index.html").resolve()
            publish(out, dict(new, **{"reverse-index.json": b"index with new receipt"}))
            self.assertTrue(prior_page.samefile(out / "index.html"))
