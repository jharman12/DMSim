import os
import unittest
from unittest.mock import patch, Mock
from contextlib import redirect_stdout
from io import StringIO

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from App import main as ui
from engine.difficulty import suggest_quantities, calculate_difficulty


class Recommendations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        self.builder = ui.EncounterBuilderTab(
            Mock(), Mock(), ui.CharacterStore(), ui.MonsterStore(), ui.EncounterStore())
        self.addCleanup(self.builder.deleteLater)

    def test_suggest_matches_difficulty(self):
        for size in (1, 4, 7):
            for level in (1, 3, 10):
                fixed = [0.25, 1]
                tiers = suggest_quantities(size, level, fixed, 0.25, 3)
                for tier, count in tiers.items():
                    self.assertEqual(tier, calculate_difficulty(size, level, fixed + [0.25] * count))
        self.assertEqual(suggest_quantities(4, 3, [], 0.25)["Medium"], 6)
        with self.assertRaises(ValueError):
            suggest_quantities(4, 3, [], None)

    def test_explicit_choice_and_cancel(self):
        b = self.builder
        b.set_current_data(dict(party=["Adrel"], enemies=["Goblin", "Goblin", "Wolf"]))
        b.enemy_list.setCurrentRow(0)
        original = b.get_current_data()
        with patch.object(ui.QInputDialog, "getItem", return_value=("", False)):
            b.suggest_enemies()
        self.assertEqual(original, b.get_current_data())
        with patch.object(ui.QInputDialog, "getItem",
                          side_effect=lambda *args: (args[3][-1], True)):
            b.suggest_enemies()
        self.assertEqual(b.get_current_data()["enemies"].count("Wolf"), 1)
        self.assertGreater(b.get_current_data()["enemies"].count("Goblin"), 2)
        self.assertEqual(b.difficulty_label.text(), "Deadly")

    def test_adjusted_trial_count(self):
        b = self.builder
        b.set_current_data(dict(party=["Adrel"], enemies=["Goblin"]))
        b.trials_spin.setValue(3)
        with (redirect_stdout(StringIO()), patch.object(b, "show_simulation_results") as results,
              patch.object(ui.QMessageBox, "warning", side_effect=AssertionError)):
            b.simulate_encounter()
        self.assertEqual(len(results.call_args.args[0].combatStats), 3)
