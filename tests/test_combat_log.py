import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtWidgets import QApplication, QLabel
from App.combat_log import TurnLogWidget, RollDetails
from engine.dice import _format_roll_log


class LogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.log = TurnLogWidget()
        self.addCleanup(self.log.deleteLater)
        self.log.log("Starting Combat!")
        self.log.prepare_serial(2)
        self.log.log("Current Turn:0\n\tHero")

    def test_attack_rolls_and_outcomes(self):
        for msg in (_format_roll_log(1, 20, [14]),
                    "\tRolling to Hit against Orc\n\t\tRoll: 14 + 4",
                    "\t\t18 hits against 15",
                    _format_roll_log(2, 6, [5, 2]),
                    "\tHero is doing 7 to Orc", "\tHero is healing Hero for 2"):
            self.log.log(msg)
        group = self.log._current_group
        rows = group.findChildren(RollDetails)
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0].detail.isHidden())
        rows[0].toggle.click()
        self.assertFalse(rows[0].detail.isHidden())
        self.assertIn("14 + 4", rows[0].detail.text())
        self.assertIn("7 (5, 2)", rows[1].detail.text())
        visible = {l.text(): l.property("eventKind") for l in group.findChildren(QLabel)}
        self.assertEqual(visible["Rolling to Hit against Orc"], "attack")
        self.assertEqual(visible["18 hits against 15"], "attack")
        self.assertEqual(visible["Hero is doing 7 to Orc"], "damage")
        self.assertEqual(visible["Hero is healing Hero for 2"], "healing")

    def test_history_after_undo(self):
        self.log.log("\tHero Wisdom save: \n\t\t11 + 2 = 13")
        group = self.log._current_group
        self.assertEqual(group.findChild(RollDetails).detail.text(), "11 + 2 = 13")
        self.log.prepare_serial(3)
        self.log.log("Current Turn:1\n\tOrc")
        self.log.set_oldest_accessible(3)
        self.assertFalse(group._accessible)
        self.log.highlight_group(3)
        requested = []
        self.log.undo_requested.connect(requested.append)
        self.log._current_group.undo_requested.emit(3)
        self.assertEqual(requested, [3])
        self.log.truncate_after_serial(3)
        self.app.processEvents()
        self.assertIs(self.log._current_group, group)
        self.log.clear()
        self.assertEqual(self.log._layout.count(), 1)
