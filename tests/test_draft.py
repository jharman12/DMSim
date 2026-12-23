"""Offscreen builder tests. All writes go to temporary stores."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from App import main as ui


class DraftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "encounters.json"
        self.path.write_text(json.dumps({"Old": {"name": "Old", "notes": "keep"}}))
        self.store = ui.EncounterStore(self.path)
        self.start = Mock()
        self.builder = ui.EncounterBuilderTab(
            self.start, Mock(), ui.CharacterStore(), ui.MonsterStore(), self.store)
        self.addCleanup(self.builder.deleteLater)

    def test_atomic_replacement(self):
        original = self.path.read_bytes()
        self.store.add_encounter("Old", [], [], [], 20, "")
        self.assertEqual(self.path.with_suffix(".json.bak").read_bytes(), original)
        self.assertEqual(ui.EncounterStore(self.path).get_encounter("Old")["notes"], "keep")
        before = self.path.read_bytes()
        replace = os.replace

        def fail_on_target(src, dst):
            if dst == self.path:
                raise PermissionError("locked")
            replace(src, dst)

        with patch("app_paths.os.replace", fail_on_target), self.assertRaises(PermissionError):
            self.store.delete_encounter("Old")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIn("Old", self.store.encounters)

    def test_unsaved_roster(self):
        b = self.builder
        b.enc_list.setCurrentRow(0)
        b.set_current_data(dict(name="Draft", party=["Adrel"], enemies=["Goblin"] * 4))
        self.assertEqual(float(b.total_cr_label.text()), 1)
        with patch.object(ui.QMessageBox, "warning") as warning:
            b.load_encounter()
            warning.assert_not_called()
        encounter = self.start.call_args.args[0].encounter
        self.assertEqual(len(encounter.enemy2List), 4)
        self.assertNotIn("Draft", self.store.encounters)

    def test_invalid_draft(self):
        for data in (dict(party=["Missing"], enemies=["Goblin"]),
                     dict(party=["Adrel"], enemies=["Unknown creature"]),
                     dict(party=["Adrel"], enemies=["Goblin"], mapImage="missing.jpg")):
            self.builder.set_current_data(data)
            with patch.object(ui.QMessageBox, "warning") as warning:
                self.builder.load_encounter()
                warning.assert_called_once()
        self.start.assert_not_called()

    def test_all_saved_encounters_roundtrip(self):
        from collections import Counter
        for name, data in ui.EncounterStore().encounters.items():
            with self.subTest(name=name):
                self.builder.set_current_data(data)
                actual = self.builder.get_current_data()
                self.assertEqual(Counter(actual["enemies"]), Counter(data["enemies"]))
                for key in ("name", "party", "npcs", "numHexes", "mapImage"):
                    self.assertEqual(data[key], actual[key])

    def test_map_preparation_without_actors(self):
        self.builder.load_encounter()
        self.assertFalse(self.start.call_args.args[0].encounter.totalList)

    def test_save_reuse_and_adjust(self):
        b = self.builder
        b.set_current_data(dict(name="New", party=["Adrel"], enemies=["Goblin"] * 2))
        b.adjust_quantity(1)
        b.save_encounter()
        self.assertEqual(b.enc_list.currentItem().text(), "New")
        self.assertEqual(self.store.get_encounter("New")["enemies"], ["Goblin"] * 3)
        b.new_encounter()
        b.use_party()
        self.assertEqual(b.get_current_data()["party"], ["Adrel"])
        self.assertFalse(b.get_current_data()["enemies"])
