from pathlib import Path
import json
import sys
import unittest
from copy import deepcopy
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model.monster import createMonsterList, monster_from_record
from model.srd_scores import ABILITIES, SCORES, combat_scores


class SrdScoreRegression(unittest.TestCase):
    def setUp(self):
        self.catalog = ROOT / "actors" / "savedObjs" / "monsters.json"
        self.original = self.catalog.read_bytes()
        self.records = json.loads(self.original)

    def test_srd_scores_used_for_matching_imports_only(self):
        self.assertEqual(len(SCORES), 233)
        names = []
        for name, scores in SCORES.items():
            record = self.records[name]
            self.assertEqual(combat_scores(name, record), dict(zip(ABILITIES, scores)))
            # Existing incomplete drafts still require a weapon or spell list.
            if "weaponList" in record or record.get("spells"):
                names.append(name)
        self.assertGreaterEqual(len(names), 213)
        actors = createMonsterList(names, self.catalog.parent)
        self.assertEqual([actor.name for actor in actors], names)
        for actor in actors:
            with self.subTest(name=actor.name):
                self.assertEqual(tuple(actor.modDict[k] for k in ABILITIES), SCORES[actor.name])
                self.assertEqual(actor.initMod, (actor.modDict["Dexterity"] - 10) // 2)
        self.assertEqual(self.catalog.read_bytes(), self.original)

    def test_repair_only_placeholder_weapons_and_mixed_attacks(self):
        from engine.combat import monster_sequence, monster_weapon_average

        veteran, dragon, giant, ogre = createMonsterList(
            ["Veteran", "Adult Silver Dragon", "Fire Giant", "Ogre"], self.catalog.parent
        )
        self.assertEqual(
            [w.name for w in monster_sequence(veteran, veteran.weaponList[0])],
            ["Longsword", "Longsword", "Shortsword"],
        )
        combo = monster_sequence(dragon, dragon.weaponList[1])
        self.assertEqual([w.name for w in combo], ["Bite", "Claw", "Claw"])
        self.assertEqual(sum(map(monster_weapon_average, combo)), 49)
        self.assertEqual(monster_weapon_average(giant.weaponList[0]), 28)
        self.assertEqual(monster_weapon_average(ogre.weaponList[0]), 13)
        custom = deepcopy(self.records["Ogre"])
        custom["weaponList"][0]["dmgMod"] = 9
        self.assertEqual(monster_from_record("Ogre", custom).weaponList[0].dmgMod, 9)
        self.assertEqual(self.catalog.read_bytes(), self.original)

    def test_save_and_initiative_use_correct_dexterity(self):
        from engine.dice import rollSave

        mage, veteran, ogre = createMonsterList(["Mage", "Veteran", "Ogre"], self.catalog.parent)
        self.assertEqual([a.initMod for a in [mage, veteran, ogre]], [2, 1, -1])
        with patch("engine.dice.r.randint", return_value=10):
            self.assertFalse(rollSave(mage, "Dexterity", 12))
            self.assertTrue(rollSave(ogre, "Dexterity", 10))

    def test_partial_edits_and_user_generated_records_retained(self):
        record = deepcopy(self.records["Mage"])
        record["modDict"]["Intelligence"] = 19
        self.assertEqual(monster_from_record("Mage", record).modDict, record["modDict"])
        record = dict(self.records["Mage"], userGenerated=True)
        self.assertEqual(monster_from_record("Mage", record).modDict, record["modDict"])
        self.assertEqual(combat_scores("Homebrew", self.records["Mage"]), record["modDict"])
        self.assertEqual(self.records, json.loads(self.original))
