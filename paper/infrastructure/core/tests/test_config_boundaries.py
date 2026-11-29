import json
from pathlib import Path
import tempfile
import unittest
from core.catalog import load_config


class ConfigBoundaries(unittest.TestCase):
    def test_fetch_config_needs_only_current_sections(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/'config.json'
            config = {'catalog_path': 'catalog.db', 'first_round': {'candidate_limit_total': 3},
                      'web_cards': {'enabled': 'historical'}, 'fetch_pipeline': {'download_workers': 4}}
            path.write_text(json.dumps(config))
            self.assertEqual(load_config(path)['catalog_path'], str((path.parent/'catalog.db').resolve()))
            config['fetch_pipeline']['download_workers'] = 151
            path.write_text(json.dumps(config))
            with self.assertRaises(ValueError):
                load_config(path)
