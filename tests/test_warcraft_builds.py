"""Character sheet and chapter-level regression checks using temporary rosters."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from model.character_builder import EXAMPLES, PRESETS, grants, preview, quick_build
from model.player import createPartyList


class WarcraftBuilds(unittest.TestCase):
    def load(self, records):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "newChars.json"
            content = json.dumps(records)
            path.write_text(content, encoding="utf-8")
            actors = createPartyList(list(records), folder + os.sep)
            self.assertEqual(path.read_text(encoding="utf-8"), content)
            self.assertEqual([a.name for a in actors], list(records))
            return actors

    def test_every_specialization_can_start_an_encounter(self):
        self.assertEqual(len({entry["group"] for entry in PRESETS.values()}), 13)
        self.assertEqual(len(PRESETS), 40)
        records = {key: dict(quick_build(key, 5), name=key) for key in PRESETS}
        for actor in self.load(records):
            with self.subTest(preset=actor.name):
                self.assertEqual(actor.classes, {PRESETS[actor.name]["base"]: 5})
                self.assertEqual(actor.builds, {actor.name: 5})
                self.assertEqual(set(actor.granted_spells), set(grants(actor.name, 5)))
                self.assertTrue(actor.weaponList)
        for invalid in (0, 21):
            with self.assertRaises(ValueError):
                quick_build("mage.fire", invalid)

    def test_level_five_character_sheets(self):
        # Independent values from the four sheets. Do not fill the missing Frost weapon.
        expected = {
            "Ilnar": ("evoker.devastation", 39, 18, 16, (8, 16, 14, 10, 13, 20), ["Unarmed Strike"]),
            "Dedun": (
                "death_knight.unholy",
                59,
                18,
                14,
                (18, 14, 16, 12, 12, 17),
                ["Lance", "Magic Halbert", "Unarmed Strike"],
            ),
            "Le Stryge": (
                "death_knight.blood",
                38,
                16,
                13,
                (18, 9, 12, 12, 12, 15),
                ["Greatsword", "Javelin", "Unarmed Strike"],
            ),
            "Throbis Warcroft": (
                "death_knight.frost",
                39,
                11,
                13,
                (18, 13, 13, 12, 12, 15),
                ["Unarmed Strike"],
            ),
        }
        actors = {a.name: a for a in self.load(EXAMPLES)}
        for name, (key, hp, ac, dc, stats, weapons) in expected.items():
            with self.subTest(name=name):
                actor = actors[name]
                self.assertEqual(actor.builds, {key: 5})
                self.assertEqual((actor.health, actor.ac, actor.spellDC, actor.speed), (hp, ac, dc, 30))
                self.assertEqual(
                    tuple(
                        actor.modDict[s]
                        for s in (
                            "Strength",
                            "Dexterity",
                            "Constitution",
                            "Intelligence",
                            "Wisdom",
                            "Charisma",
                        )
                    ),
                    stats,
                )
                self.assertEqual([w.name for w in actor.weaponList], weapons)
                self.assertFalse(set(actor.granted_spells) - (set(actor.spells) | actor.manual_spells))
        self.assertEqual(actors["Ilnar"].spells["Fire Bolt"]["dice"], ["2d10"])
        self.assertIn("Frostscythe", actors["Dedun"].known_spells)
        self.assertIn("Chains of Ice", actors["Le Stryge"].known_spells)
        self.assertIn("none", preview(EXAMPLES["Throbis Warcroft"]))
        (draft,) = [actor for actor in actors.values() if actor.name not in expected]
        self.assertIn("draft", draft.name.lower())
        self.assertEqual(draft.builds, {"hunter.marksmanship": 5})
        self.assertEqual(draft.weaponList[0].name, "Longbow")

    def test_grants_follow_class_level_and_chosen_column(self):
        key = "death_knight.blood"
        self.assertEqual(grants(key, 1), [])
        self.assertEqual(grants(key, 2), ["Rune Strike"])
        self.assertCountEqual(grants(key, 3), ["Rune Strike", "Death Grip", "Vampiric Blood"])
        self.assertCountEqual(
            grants("death_knight.frost", 5),
            ["Rune Strike", "Death Grip", "Death and Decay", "Chains of Ice", "Frostscythe"],
        )
        self.assertCountEqual(
            grants("demon_hunter.havoc", 5), ["Throw Glaive", "Sigil of Flame", "Fel Rush", "Eye Beam"]
        )
        self.assertCountEqual(
            grants("evoker.devastation", 5),
            ["Chromatic Orb", "Dragon's Breath", "Fly", "Azure Strike", "Scorching Ray", "Fireball"],
        )
        self.assertIn("Prayer of Mending", grants("priest.discipline", 5))
        self.assertIn("Void Eruption", grants("priest.shadow", 9))
        self.assertIn("Mass Cure Wounds", grants("paladin.holy", 17))
        self.assertNotIn("Mass Cure Wounds", grants("paladin.protection", 17))

    def test_v2_explicit_empty_keeps_only_grants(self):
        empty = quick_build("mage.fire", 5)
        empty["known_spells"] = []
        missing = empty.copy()
        del missing["known_spells"]
        holy = quick_build("paladin.holy", 3)
        holy["known_spells"] = []
        first, second, third = self.load({"Empty": empty, "Default": missing, "Holy": holy})
        self.assertEqual(first.spells, {})
        self.assertIn("Fire Bolt", second.spells)
        self.assertCountEqual(third.spells, ["Cure Wounds", "Healing Word"])
        self.assertEqual(third.spells["Healing Word"]["source"], "Paladin")

    def test_multiclass_preparation_limits_and_source_dc(self):
        row = quick_build("priest.discipline", 3)
        row["class"] = {"Cleric": 3, "Wizard": 2}
        row["level"] = 5
        row["mods"].update(int=12, wis=18)
        row["known_spells"] = ["Fire Bolt", "Fireball"]
        (actor,) = self.load({"Multi": row})
        self.assertEqual(actor.spellSlots["3"], 2)
        self.assertNotIn("Fireball", actor.spells)
        self.assertIn("Fireball", actor.manual_spells)
        self.assertNotIn("Prayer of Mending", actor.granted_spells)
        for name, source, dc in [("Guiding Bolt", "Cleric", 15), ("Fire Bolt", "Wizard", 12)]:
            spell = actor.spells[name]
            self.assertEqual((spell["source"], spell["dc"], spell["attack_mod"]), (source, dc, dc - 8))
