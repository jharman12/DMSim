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
from model.character_builder import EXAMPLES, PRESETS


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

    def test_examples_roundtrip_without_modifying_database_on_fill(self):
        editor = self.editor
        for name, example in EXAMPLES.items():
            with self.subTest(name=name):
                before = editor.store.get_names()
                editor.quick_combo.setCurrentIndex(editor.quick_combo.findData(name))
                self.assertFalse(editor.quick_level.isEnabled())
                editor.quick_apply.click()
                self.assertEqual(editor.store.get_names(), before)
                self.assertEqual(editor.name_input.text(), name)
                editor.saveCharacter()
                saved = editor.store.get(name)
                for key in ("builds", "mods", "weapons", "sheet_traits", "hp", "ac", "known_spells"):
                    self.assertEqual(saved[key], example[key])

    def test_mount_masteries_and_sorcery_controls(self):
        from types import SimpleNamespace
        from PyQt5.QtWidgets import QPushButton
        from App.action_panel import TurnActionPanel
        from engine.evoker import convert_slot

        editor = self.editor
        for name in ("Dedun", "Ilnar"):
            editor.quick_combo.setCurrentIndex(editor.quick_combo.findData(name))
            editor.quick_apply.click()
            if name == "Dedun":
                editor.trait_inputs["steed"].setText("Undead")
                editor.trait_inputs["masteries"].setText("Lance, Halberd")
            editor.saveCharacter()
        rider, caster = createPartyList(["Dedun", "Ilnar"], str(self.path.parent) + os.sep)
        self.assertEqual(rider.sheet_traits["steed"], "Undead")
        self.assertEqual(rider.sheet_traits["masteries"], ["Lance", "Halberd"])
        self.assertNotIn("steed", caster.sheet_traits)
        panel = TurnActionPanel()
        self.addCleanup(panel.deleteLater)
        panel._textScale = SimpleNamespace(SM=10, XS=9, size=lambda n:n)
        panel.convert_sorcery_slot = convert_slot
        caster.resources["Sorcery Points"] = 0
        caster.spellSlots["3"] += 1
        panel.buildSpellSlots(caster)
        self.assertEqual(len(panel.spell_slot_widgets["3"]), 3)
        next(b for b in panel.findChildren(QPushButton) if b.text()=="Convert to 2 SP").click()
        self.assertEqual(caster.resources["Sorcery Points"], 2)
        self.assertEqual(caster.spellSlots["2"], 2)

    def test_all_presets_and_manual_adjustments(self):
        editor = self.editor
        for key, preset in PRESETS.items():
            with self.subTest(key=key):
                editor.quick_combo.setCurrentIndex(editor.quick_combo.findData(key))
                editor.quick_level.setValue(5)
                editor.quick_apply.click()
                self.assertEqual(editor.class_widgets[0]["build_combo"].currentData(), key)
                self.assertIn(preset["label"], editor.build_preview.text())
                if preset["base"] == "Warlock":
                    self.assertEqual(editor.pool_inputs["Pact Magic"].value(), 2)
                if key == "death_knight.blood":
                    self.assertFalse(editor.trait_inputs["rune_weapon"].isHidden())
                    self.assertTrue(editor.trait_inputs["brews"].isHidden())
        self.assertFalse(self.path.exists())
        editor.quick_combo.setCurrentIndex(editor.quick_combo.findData("death_knight.frost"))
        editor.quick_apply.click()
        editor.weapon_widgets[0]["name"].setText("Iceblade")
        self.assertIn("Iceblade", editor.build_preview.text())
        editor.strategy_input.setCurrentText("Aggressive")
        editor.role_input.setCurrentText("Support")
        editor.speed_input.setValue(35)
        editor.trait_inputs["rune_weapon"].setText("Iceblade")
        editor.trait_inputs["saves"].setText("Wisdom, Charisma")
        editor.addClassFromData({"name": "Ranger", "level": 2, "build": "hunter.survival"})
        editor.saveCharacter()
        saved = editor.store.get("Hero")
        self.assertEqual(saved["class"], {"Paladin": 5, "Ranger": 2})
        self.assertEqual(saved["builds"], {"Paladin": "death_knight.frost", "Ranger": "hunter.survival"})
        self.assertEqual(saved["sheet_traits"], {"rune_weapon": "Iceblade", "saves": ["Wisdom", "Charisma"]})
        self.assertEqual((saved["role"], saved["strategy"], saved["speed"]), ("Support", "Aggressive", 35))
        editor.class_widgets[1]["delete_btn"].click()
        editor.class_widgets[0]["class_combo"].setCurrentText("Wizard")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            editor.saveCharacter()
        self.assertEqual(editor.store.get("Hero")["builds"], {})
        self.assertEqual(editor.store.get("Hero")["sheet_traits"], saved["sheet_traits"])

    def test_legacy_opt_in_and_resource_overrides(self):
        editor = self.editor
        legacy = {key: value for key, value in EXAMPLES["Dedun"].items()
                  if key not in ("schema_version", "builds", "role", "strategy", "sheet_traits")}
        editor.store.upsert("Dedun", legacy)
        editor.loadCharacter("Dedun")
        self.assertFalse(editor.use_v2.isChecked())
        self.assertFalse(editor.role_input.isEnabled())
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            editor.saveCharacter()
            self.assertNotIn("schema_version", editor.store.get("Dedun"))
            editor.use_v2.setChecked(True)
            combo = editor.class_widgets[0]["build_combo"]
            combo.setCurrentIndex(combo.findData("death_knight.unholy"))
            self.assertIn("Death Grip", editor.all_spells)
            self.assertNotIn("Bonestorm", editor.all_spells)
            self.assertNotIn("Eye Beam", editor.all_spells)
            editor.pool_inputs["Death Coil"].setValue(0)
            editor.saveCharacter()
        self.assertEqual(editor.store.get("Dedun")["starting_resources"], {"Death Coil": 0})
        self.assertEqual(editor.pool_inputs["Death Coil"].value(), 0)
        editor.quick_combo.setCurrentIndex(editor.quick_combo.findData("Dedun"))
        editor.quick_apply.click()
        self.assertEqual(editor.pool_inputs["Death Coil"].value(), 4)

    def test_protector_choice_and_brews(self):
        editor = self.editor
        editor.quick_combo.setCurrentIndex(editor.quick_combo.findData("shaman.enhancement"))
        editor.quick_apply.click()
        editor.protector_input.setCurrentText("Hinder")
        editor.saveCharacter()
        self.assertEqual(editor.store.get("Hero")["sheet_traits"]["protector"], "Hinder")
        editor.quick_combo.setCurrentIndex(editor.quick_combo.findData("monk.brewmaster"))
        editor.quick_level.setValue(17)
        editor.quick_apply.click()
        self.assertEqual(editor.protector_input.currentData(), "")
        editor.name_input.setText("Brewmaster")
        editor.trait_inputs["brews"].setText("Stumbling Monk, Heavenly Spirit")
        editor.saveCharacter()
        self.assertEqual(editor.store.get("Brewmaster")["sheet_traits"]["brews"],
                         ["Stumbling Monk", "Heavenly Spirit"])


if __name__ == "__main__":
    unittest.main()
