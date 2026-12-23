"""Verify single- and multi-class loading independently of campaign edits."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from model.player import createPartyList


class MulticlassLoading(unittest.TestCase):
    def test_classes(self):
        common = dict(ac=15, hp=35, mods={}, weapons=[], image=None)
        records = {
            "Sorcerer": {**common, "class": "Sorcerer", "level": 5},
            "Hybrid": {**common, "class": {"Fighter": 5, "Wizard": 3}, "level": 8},
        }
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "newChars.json").write_text(json.dumps(records))
            single, hybrid = createPartyList(list(records), tmp + os.sep)
        self.assertEqual(single.classes, {"Sorcerer": 5})
        self.assertEqual(single.lvl, 5)
        self.assertEqual(hybrid.lvl, 8)
        self.assertEqual(hybrid.getClassLevel("Fighter"), 5)
        self.assertEqual(hybrid.getClassLevel("Wizard"), 3)
        self.assertFalse(hybrid.hasClass("Cleric"))
        self.assertEqual([hybrid.spellSlots[str(i)] for i in (1, 2, 3)], [4, 2, 0])
        self.assertEqual(hybrid.twoAttacks, 1)


if __name__ == "__main__":
    unittest.main()
