"""Offscreen character editing, using only temporary character files."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PyQt5.QtWidgets import QApplication, QMessageBox
from App.newCharWindow import CharacterStore, CharacterEditor
from model.player import createPartyList


class CharacterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "newChars.json"
        self.editor = CharacterEditor(CharacterStore(self.path))
        self.addCleanup(self.editor.deleteLater)
        self.events = []
        self.editor.characterSaved.connect(lambda *args: self.events.append(args))
        self.editor.name_input.setText("Hero")

    def test_starter_is_playable(self):
        editor = self.editor
        editor.save_add_btn.click()
        self.assertEqual(self.events, [("Hero", True)])
        hero, = createPartyList(["Hero"], str(self.path.parent) + os.sep)
        self.assertEqual((hero.health, hero.ac), (10, 10))
        self.assertEqual(hero.getClassLevel("Fighter"), 1)
        self.assertEqual(hero.weaponList[0].name, "Longsword")
        self.assertEqual(editor.character_selector.currentText(), "Hero")

    def test_duplicate_and_cancel_overwrite(self):
        editor = self.editor
        editor.image_path = "missing-portrait.png"
        editor.addSpellFromData("Fire Bolt")
        editor.saveCharacter()
        before = self.path.read_bytes()
        editor.hp_input.setValue(15)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            editor.saveCharacter()
        self.assertEqual(self.path.read_bytes(), before)
        editor.duplicateCharacter()
        editor.saveCharacter()
        self.assertEqual(self.events, [("Hero", False), ("Hero copy", False)])
        original = editor.store.get("Hero")
        copy = editor.store.get("Hero copy")
        self.assertEqual(original["hp"], 10)
        self.assertEqual(copy["hp"], 15)
        self.assertEqual(copy["image"], "missing-portrait.png")
        self.assertEqual(copy["known_spells"], ["Fire Bolt"])
        self.assertEqual(self.path.with_suffix(".json.bak").read_bytes(), before)

    def test_invalid_classes_and_failed_save(self):
        editor = self.editor
        editor.addClassFromData({"name": "Fighter", "level": 2})
        with patch.object(QMessageBox, "warning") as warning:
            editor.saveCharacter()
            editor.class_widgets[1]["class_combo"].setCurrentText("Bard")
            editor.class_widgets[1]["level_spin"].setValue(20)
            editor.saveCharacter()
            editor.class_widgets[1]["delete_btn"].click()
            self.assertEqual(editor.level_input.value(), 1)
            with patch("app_paths.atomic_write", side_effect=PermissionError("locked")):
                editor.saveCharacter()
            self.assertEqual(warning.call_count, 3)
        self.assertFalse(self.events)
        self.assertFalse(self.path.exists())
        self.assertFalse(editor.store.get_names())


if __name__ == "__main__":
    unittest.main()
