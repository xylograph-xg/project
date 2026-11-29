import unittest

from oled_formulas import api, owner


class ProjectEntry(unittest.TestCase):
    def test_owner_status_is_public_and_card_hook_cannot_dispatch(self):
        self.assertIs(api.owner_status, owner.status)
        with self.assertRaisesRegex(RuntimeError, owner.LABEL):
            api.run({})
