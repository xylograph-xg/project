import unittest
from pathlib import Path
from reading.api import library_index__is_reading_asset as reading_asset
from .intake import match


class SidecarMatching(unittest.TestCase):
    def test_publisher_stem_and_local_scope(self):
        root = Path('/library')
        aliases = {root/'d0mh01666g.pdf': {'rsc'}, root/'other'/'paper.pdf': {'second'}}
        for filename in ['d0mh01666g1_suppl.pdf', 'D0MH01666G-SI-001.pdf',
                         'SUP_d0mh01666g.docx', 'd0mh01666g补充材料.pdf']:
            self.assertTrue(reading_asset(root/filename,root))
            self.assertEqual(match(root/filename,aliases,root),'rsc')
        self.assertIsNone(match(root/'sup.pdf',aliases,root))
        self.assertEqual(match(root/'other/补充材料/d0mh01666g_sup.pdf',aliases,root),'second')
        aliases[root/'more/d0mh01666g.pdf'] = {'third'}
        self.assertIsNone(match(root/'incoming/d0mh01666g_sup.pdf',aliases,root))
        self.assertFalse(reading_asset(root/'superconductivity.pdf',root))
