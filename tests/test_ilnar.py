"""Ilnar level-5 sheet. Exercise complete action selection and payment."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import combat, evoker, features
from engine.persistent import end_concentration
from model.character_builder import EXAMPLES, quick_build
from model.map import Map
from model.player import createPartyList


class Ilnar(unittest.TestCase):
    def setUp(self):
        rows = {"Ilnar": EXAMPLES["Ilnar"]}
        rows.update({name: quick_build("warrior.fury", 5) for name in ("Friend", "Near", "Far")})
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "newChars.json").write_text(json.dumps(rows))
            self.a, self.ally, self.near, self.far = createPartyList(list(rows), folder + os.sep)
        self.grid = Map(20, [], [])
        self.grid.party = [self.a, self.ally]
        self.grid.enemy = [self.near, self.far]
        for actor, coord in zip(self.grid.party + self.grid.enemy, [(4, 4), (4, 2), (4, 6), (4, 12)]):
            self.grid.repositionActor(actor, coord)
        combat.begin_turn(self.a, self.grid)

    def choices(self, actor=None):
        return {c.name: c for c in combat.available_actions(actor or self.a, self.grid)[0]}

    def cast(self, name, point=None, actor=None):
        choice = self.choices(actor)[name]
        if point is not None:
            choice.targets = [point]
        choice.moveCoord = choice.currCoord
        self.assertTrue(combat.doAction(actor or self.a, self.grid, choice))

    def again(self):
        combat.finish_turn(self.a, self.grid)
        combat.begin_turn(self.a, self.grid)

    def test_sheet_and_font(self):
        a = self.a
        self.assertEqual(a.manual_spells, {"Mage Hand", "Light", "Message"})
        self.assertEqual((a.health, a.ac, a.spellDC, a.spellAttackMod), (39, 18, 16, 8))
        self.assertEqual(a.spells["Arcane Pulse"]["source"], "Blood Elf Lineage")
        self.assertEqual(a.spells["Thunderclap"]["source"], "Mark of Storm")
        self.assertFalse(evoker.convert_slot(a, 1))
        self.cast("Create Spell Slot 3")
        self.assertEqual(a.resources[evoker.SP], 0)
        self.assertEqual(a.spellSlots["3"], 3)
        self.assertTrue(evoker.convert_slot(a, 1))
        self.assertTrue(a.hasAction)
        self.assertEqual(a.spellSlots["1"], 3)
        features.rest(a)
        self.assertEqual(a.resources[evoker.SP], 3)
        features.rest(a)
        self.assertEqual(a.resources[evoker.SP], 3)
        features.rest(a, long=True)
        self.assertEqual(a.resources[evoker.SP], 5)
        self.assertEqual(a.spellSlots["3"], 2)

    def test_quickened_budget_and_cantrip_followup(self):
        with patch("engine.combat.attack_roll", return_value=16):
            self.cast("Quickened Fire Bolt", (4, 6))
            self.assertEqual(self.a.resources[evoker.SP], 3)
            self.assertTrue(self.a.hasAction)
            self.assertNotIn("Fireball", self.choices())
            self.cast("Fire Bolt", (4, 6))
            self.assertEqual(features.effect(self.near, "Burning").value, 2)
            self.again()
            self.cast("Fireball", (4, 12))
            self.assertNotIn("Quickened Fire Bolt", self.choices())

    def test_transmutation_is_local_and_affects_hot_streak(self):
        with patch("engine.combat.attack_roll", return_value=16):
            self.cast("Transmuted Fire Bolt · Cold", (4, 6))
            self.assertFalse(features.effect(self.near, "Burning"))
            self.assertEqual(self.a.spells["Fire Bolt"]["effect"], "Fire")
            self.again()
            self.cast("Transmuted Shocking Grasp · Fire", (4, 6))
            self.assertTrue(features.effect(self.near, "Burning"))
            self.assertEqual(self.a.resources[evoker.SP], 3)

    def test_chromatic_orb_bounce_does_not_spend_metamagic(self):
        with (
            patch("engine.combat.attack_roll", return_value=16),
            patch("engine.evoker.rollDice", return_value=[2, 2, 4]),
        ):
            self.cast("Chromatic Orb · Acid", (4, 6))
        for enemy in self.grid.enemy:
            self.assertEqual(enemy.health, enemy.maxHealth - 8)
        self.assertEqual(self.a.resources[evoker.SP], 5)
        self.assertEqual(self.a.spellSlots["1"], 3)

    def test_lineage_free_then_paid_and_pulse(self):
        self.a.health = 10
        with patch("engine.evoker.rollDice", side_effect=lambda n, *_: [2] * n):
            self.cast("Arcane Vigor")
            self.assertEqual(self.a.health, 19)
            self.assertEqual(self.a.resources["Evoker Hit Dice"], 3)
            self.assertEqual(self.a.spellSlots["2"], 3)
            self.assertFalse(self.a._slot_spent)
            with patch("engine.evoker.rollSave", return_value=True):
                self.cast("Arcane Pulse")
            self.assertEqual(self.near.health, self.near.maxHealth - 2)
            self.assertEqual(self.far.health, self.far.maxHealth)
            self.assertEqual(self.ally.health, self.ally.maxHealth)
            combat.begin_turn(self.near, self.grid)
            self.assertEqual(self.near.speed, 20)
            self.again()
            self.cast("Arcane Vigor")
            self.assertEqual(self.a.spellSlots["2"], 2)

    def test_concentration_and_flight(self):
        self.cast("Quickened Fly", (4, 2))
        self.assertEqual(self.a.resources[evoker.SP], 3)
        combat.begin_turn(self.ally, self.grid)
        self.assertEqual(self.ally.speed, 60)
        end_concentration(self.a, self.grid)
        combat.begin_turn(self.ally, self.grid)
        self.assertEqual(self.ally.speed, 30)
        self.again()
        self.cast("Dragon's Breath", (4, 2))
        self.assertIn(evoker._EXHALE, self.choices(self.ally))
        end_concentration(self.a, self.grid)
        self.assertNotIn(evoker._EXHALE, self.choices(self.ally))

    def test_mark_of_storm_and_detect_magic(self):
        with patch("engine.evoker.rollSave", return_value=True):
            self.cast("Gust of Wind", (4, 6))
            self.assertEqual(self.a.resources["Gust of Wind"], 0)
            self.assertEqual(self.a.spellSlots["2"], 3)
            self.assertNotEqual(self.grid.arrayCenters[(4, 6)], self.near)
        self.again()
        self.cast("Detect Magic")
        self.assertEqual(self.a.resources["Detect Magic"], 0)
        self.assertEqual(self.a.spellSlots["1"], 4)
        self.assertEqual(self.a.concentration_spell.spell_name, "Detect Magic")

    def test_ai_respects_immunity_and_preserves_manual_options(self):
        self.near.sheet_traits["immunities"] = ["Fire"]
        base = combat.myAction("Fire Bolt", "Sdmg", 11, 1, (4, 4), (4, 4), [(4, 6)])
        versions = evoker.variants(self.a, [base], self.grid)
        self.assertEqual(base.mod, 0)
        suggested = features.recommend(self.a, [base] + versions, self.grid)
        self.assertTrue(suggested.name.startswith("Transmuted Fire Bolt"))
        self.assertEqual(self.a.resources[evoker.SP], 5)
        self.a.resources[evoker.SP] = 0
        self.assertFalse(combat.doAction(self.a, self.grid, suggested))
        self.assertTrue(self.a.hasAction)

    def test_flaming_sphere_end_step_and_ram(self):
        self.cast("Flaming Sphere", (4, 6))
        focus = self.a.concentration_spell
        self.assertEqual(focus.spell_name, "Flaming Sphere")
        self.assertEqual(self.grid.arrayCenters[focus.center], "")
        with (
            patch("engine.evoker.rollSave", return_value=True),
            patch("engine.evoker.rollDice", return_value=[3, 4]),
        ):
            evoker.end(self.near, self.grid)
            self.assertEqual(self.near.health, self.near.maxHealth - 7)
            self.cast(evoker._RAM, (4, 12))
            self.assertEqual(self.far.health, self.far.maxHealth - 7)
            self.assertEqual(self.a.spellSlots["2"], 2)
        end_concentration(self.a, self.grid)
        self.assertNotIn(evoker._RAM, self.choices())
