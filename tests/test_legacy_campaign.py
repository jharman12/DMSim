"""Regression coverage for pre-Warcraft rosters and mid-turn campaign saves."""

import json
import os
import pickle
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "App")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox
from main import CharacterStore, EncounterStore, MapWidget, SimController
from model.Interactive.interactiveEncounter import interactiveEncounter
from model.monster import createMonsterList
from model.player import createPartyList


class LegacyCampaign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = folder.name + os.sep
        for name in ("newChars.json", "encounters.json", "monsters.json"):
            shutil.copyfile(ROOT / "actors" / "savedObjs" / name, self.root / name)

    def test_all_character_records(self):
        path = self.root / "newChars.json"
        before = path.read_bytes()
        records = json.loads(before)
        store = CharacterStore(path)
        self.assertTrue(records)
        self.assertEqual(store.characters, records)
        party = createPartyList(list(records), self.path)
        self.assertEqual([a.name for a in party], list(records))
        for actor in party:
            with self.subTest(name=actor.name):
                row = records[actor.name]
                classes = row["class"]
                if isinstance(classes, str):
                    classes = {classes: row["level"]}
                self.assertEqual(actor.classes, classes)
                self.assertEqual(actor.lvl, row["level"])
                self.assertEqual((actor.health, actor.ac), (row["hp"], row["ac"]))
                self.assertEqual(actor.known_spells, set(row.get("known_spells") or ()) or None)
                self.assertEqual([w.name for w in actor.weaponList], [w["name"] for w in row["weapons"]])
        self.assertEqual(path.read_bytes(), before)

    def test_all_encounters_keep_roster_order_and_duplicates(self):
        path = self.root / "encounters.json"
        before = path.read_bytes()
        records = json.loads(before)
        store = EncounterStore(path)
        self.assertTrue(records)
        for name, row in records.items():
            with self.subTest(encounter=name):
                saved = store.get_encounter(name)
                self.assertEqual(saved, row)
                enc = interactiveEncounter(
                    createPartyList(saved["party"], self.path),
                    createPartyList(saved["npcs"], self.path),
                    createMonsterList(saved["enemies"], self.path),
                    saved["numHexes"],
                    saved["mapImage"],
                )
                self.assertEqual([a.catalog_name for a in enc.party2List], row["party"] + row["npcs"])
                self.assertEqual([a.catalog_name for a in enc.enemy2List], row["enemies"])
                self.assertEqual(len({a.actor_id for a in enc.totalList}), len(enc.totalList))
        self.assertEqual(path.read_bytes(), before)

    def test_legacy_save_first_undo_restores_spent_resources(self):
        enc = interactiveEncounter(
            createPartyList(["Cobo", "Adrel"], self.path),
            [],
            createMonsterList(["Goblin"], self.path),
            20,
            str(ROOT / "App" / "Maps" / "TestingMap.webp"),
        )
        window = MapWidget(SimController(enc))
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.controller.set_manual_actors, set())
        window.controller.set_manual_actors(set())
        enc.sortedInitList = dict.fromkeys(enc.party2List + enc.enemy2List, 1)
        window.run_command()
        caster = window.actor
        self.assertEqual(caster.name, "Cobo")
        caster.spellSlots["1"] -= 1
        caster.hasAction = False
        caster.reaction = 0
        caster.health -= 7
        save = self.root / "campaign.dmsave"
        with (
            patch.object(QFileDialog, "getSaveFileName", return_value=(str(save), "")),
            patch.object(QMessageBox, "critical", side_effect=AssertionError),
        ):
            window.saveEncounter()
        state = pickle.loads(save.read_bytes())
        legacy = {
            key: state[key] for key in ("encounter", "turn_serial", "oldest_serial", "encounter_started")
        }
        for actor in legacy["encounter"].totalList:
            del actor.actor_id
        with patch.object(interactiveEncounter, "calcTurn", side_effect=AssertionError):
            window.restore_from_save(pickle.loads(pickle.dumps(legacy)))
            for step in ("resume", "undo"):
                if step == "undo":
                    window.actor.health -= 5
                    window.actor.spellSlots["1"] -= 1
                    window.actor.hasAction = True
                    window.undoTurn()
                with self.subTest(step=step):
                    active = window.actor
                    self.assertIs(active, window.myEncounter.party2List[0])
                    self.assertIsNot(active, caster)
                    self.assertEqual(active.classes, caster.classes)
                    self.assertEqual(active.health, caster.health)
                    self.assertEqual(active.spellSlots, caster.spellSlots)
                    self.assertFalse(active.hasAction)
                    self.assertEqual(active.reaction, 0)
