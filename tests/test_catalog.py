"""Exercise the real catalog read-only and edit isolated legacy records."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PyQt5.QtWidgets import QApplication, QMessageBox, QFileDialog
from App import spellEditor
from App.monsterWindow import MonsterEditor, MonsterStore
from model.monster import createMonsterList


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "monsters.json"
        self.record = {
            "name": "Guard", "health": 9, "ac": 14, "speed": 30, "size": 25,
            "modDict": {"Dexterity": 12}, "type": "humanoid",
            "weaponList": [{"name": "Sword", "attackType": "Melee", "range": 5,
                            "attackMod": 4, "dmgMod": 2, "diceCount": 1, "diceType": 6}],
            "legActions": [1, ["Sword"]], "spells": {"Fire Bolt": 3},
        }

    def test_catalog_and_editor_agree(self):
        store = MonsterStore()
        before = store.file_path.read_bytes()
        editor = MonsterEditor(store)
        names = store.get_playable_names()
        self.assertEqual([a.name for a in createMonsterList(names, store.file_path.parent)], names)
        for name in store.get_names():
            editor.load_monster(name)
            self.assertEqual(editor.current_monster, name)
            self.assertEqual(bool(store.validation_error(name)), name not in names)
        editor.repair_only.setChecked(True)
        self.assertEqual(editor.list_widget.count(), len(store.errors))
        self.assertEqual(store.file_path.read_bytes(), before)

    def test_legacy_formats_and_independent_instances(self):
        for records in ([self.record], {"monsters": [self.record]}, {"Guard": self.record}):
            self.path.write_text(json.dumps(records))
            a, b = createMonsterList(["Guard", "Guard"], self.path.parent)
            self.assertEqual(a.health, 9)
            self.assertEqual(a.legActionWeapon[0].diceType, [6])
            a.spells["Fire Bolt"][0] = 0
            a.weaponList[0].diceType[0] = 10
            self.assertEqual(b.spells["Fire Bolt"][0], 3)
            self.assertEqual(b.weaponList[0].diceType, [6])

    def test_unresolved_names_reported_together(self):
        self.path.write_text(json.dumps({"Guard": self.record, "Draft": {}}))
        with self.assertRaises(ValueError) as failure:
            createMonsterList(["Guard", "Draft", "Typo"], self.path.parent)
        for name in ("Draft", "Typo"):
            self.assertIn(name, str(failure.exception))

    def test_user_generated_filter_and_removal(self):
        records = {name: {**self.record, "name": name, "userGenerated": flag}
                   for name, flag in [("Guard", False), ("Ice Guard", True),
                                      ("Wolf", True), ("Old Guard", "false")]}
        records["Legacy Guard"] = self.record
        self.path.write_text(json.dumps(records))
        before = self.path.read_bytes()
        store = MonsterStore(self.path)
        editor = MonsterEditor(store)
        editor.user_only.setChecked(True)
        self.assertEqual(editor.list_widget.count(), 2)
        editor.search_input.setText("guard")
        self.assertEqual(editor.list_widget.count(), 1)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No) as ask:
            editor.delete_shown.click()
            self.assertEqual(self.path.read_bytes(), before)
            ask.return_value = QMessageBox.Yes
            editor.delete_shown.click()
        del records["Ice Guard"]
        self.assertEqual(json.loads(self.path.read_bytes()), records)
        self.assertEqual(self.path.with_suffix(".json.bak").read_bytes(), before)
        store.delete_user_generated(store.get_names())
        del records["Wolf"]
        self.assertEqual(json.loads(self.path.read_bytes()), records)

    def test_installed_campaign_can_add_missing_entries_without_replacing_edits(self):
        bundle = self.path.parent / "bundle"
        catalog = bundle / "actors" / "savedObjs" / "monsters.json"
        catalog.parent.mkdir(parents=True)
        catalog.write_text(json.dumps({
            "Guard": {**self.record, "userGenerated": True, "health": 100},
            "Wolf": {**self.record, "name": "Wolf", "userGenerated": True},
            "Other": {**self.record, "name": "Other"},
        }))
        self.path.write_text(json.dumps({"Guard": self.record}))
        editor = MonsterEditor(MonsterStore(self.path))
        with (patch("App.monsterWindow._root", bundle),
              patch.object(QMessageBox, "question", return_value=QMessageBox.Yes)):
            editor.add_bundled_monsters()
        self.assertEqual(editor.store.get_names(), ["Guard", "Wolf"])
        self.assertEqual(editor.store.get("Guard"), self.record)
        self.assertTrue(editor.store.is_user_generated("Wolf"))

    def test_edit_and_roll_mixed_damage(self):
        from engine.combat import monster_weapon_damage
        self.record.update(userGenerated=True, statBlock="Original", spells={"Cone of Cold": 1})
        self.record["weaponList"][0].update(diceCount=[1, 3], diceType=[6, 6])
        self.path.write_text(json.dumps({"Guard": self.record}))
        store = MonsterStore(self.path)
        editor = MonsterEditor(store)
        editor.load_monster("Guard")
        with (patch.object(QMessageBox, "question", return_value=QMessageBox.Yes),
              patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning") as warn):
            editor.save_monster()
            warn.assert_not_called()
        self.assertTrue(store.is_user_generated("Guard"))
        self.assertEqual(store.get("Guard")["statBlock"], "Original")
        actor, = createMonsterList(["Guard"], self.path.parent)
        with patch("engine.combat.rollDice", side_effect=lambda n, d, m: [d] * n):
            self.assertEqual(monster_weapon_damage(actor.weaponList[0], None), 26)
            self.assertEqual(monster_weapon_damage(actor.weaponList[0], None, True), 50)

    def test_repair_preserves_metadata_and_backup(self):
        self.record.pop("health")
        self.path.write_text(json.dumps({"Guard": self.record}))
        before = self.path.read_bytes()
        store = MonsterStore(self.path)
        editor = MonsterEditor(store)
        self.assertFalse(store.get_playable_names())
        changes = []
        store.catalogChanged.connect(lambda: changes.append(store.get_playable_names()))
        editor.load_monster("Guard")
        editor.hp_input.setValue(12)
        with (patch.object(QMessageBox, "question", return_value=QMessageBox.Yes),
              patch.object(QMessageBox, "information"), patch.object(QMessageBox, "warning") as warn):
            editor.save_monster()
            warn.assert_not_called()
        self.assertEqual(changes, [["Guard"]])
        self.assertEqual(store.get("Guard")["type"], "humanoid")
        self.assertEqual(self.path.with_suffix(".json.bak").read_bytes(), before)
        self.assertEqual(createMonsterList(["Guard"], self.path.parent)[0].health, 12)

    def test_import_rollback_and_upsert_metadata(self):
        store = MonsterStore(self.path)
        store.upsert("Guard", self.record)
        store.upsert("Guard", {"health": 10})
        self.assertEqual(store.get("Guard")["type"], "humanoid")
        before = self.path.read_bytes()
        editor = MonsterEditor(store)
        imported = self.path.parent / "import.json"
        imported.write_text(json.dumps({"Wolf": self.record}))
        with (patch.object(QFileDialog, "getOpenFileName", return_value=(str(imported), "")),
              patch.object(QMessageBox, "question", return_value=QMessageBox.No) as ask,
              patch.object(QMessageBox, "warning") as warning):
            editor.load_json_file()
            ask.assert_called_once()
            self.assertEqual(before, self.path.read_bytes())
            ask.return_value = QMessageBox.Yes
            with patch("App.monsterWindow.atomic_write", side_effect=PermissionError("locked")):
                editor.load_json_file()
                warning.assert_called_once()
            self.assertEqual(store.get_names(), ["Guard"])
            self.assertEqual(before, self.path.read_bytes())
            editor.load_json_file()
            self.assertEqual(store.get_names(), ["Wolf"])
            self.assertEqual(self.path.with_suffix(".json.bak").read_bytes(), before)

    def test_spell_edit_rollback_and_metadata(self):
        spell = {"lvl": 0, "combat": "n", "range": "30 ft", "custom": "keep"}
        self.path.write_text(json.dumps({"Light": spell}))
        before = self.path.read_bytes()
        with (patch.object(spellEditor, "_SPELL_PATH", self.path),
              patch.object(QMessageBox, "question", return_value=QMessageBox.No) as ask,
              patch.object(QMessageBox, "information"),
              patch.object(QMessageBox, "critical") as critical,
              patch.object(QMessageBox, "warning", return_value=QMessageBox.Yes) as warning):
            editor = spellEditor.SpellEditorTab()
            signals = []
            editor.spellsChanged.connect(lambda: signals.append(True))
            editor._list.setCurrentRow(0)
            editor._name_edit.setText("Glow")
            editor._save_spell()
            ask.assert_called_once()
            ask.return_value = QMessageBox.Yes
            with patch("app_paths.atomic_write", side_effect=PermissionError("locked")):
                editor._save_spell()
                editor._delete_spell()
            critical.assert_not_called()
            self.assertGreaterEqual(warning.call_count, 2)
            self.assertEqual(editor._spells, {"Light": spell})
            self.assertEqual(self.path.read_bytes(), before)
            self.assertEqual(signals, [])
            editor._save_spell()
            self.assertEqual(signals, [True])
            self.assertEqual(json.loads(self.path.read_text())["Glow"]["custom"], "keep")
            self.assertEqual(self.path.with_suffix(".json.bak").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
