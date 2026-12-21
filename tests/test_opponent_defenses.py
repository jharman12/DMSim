"""Use encounter opponents as loaded by the desktop and batch engines."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch
from engine import features, combat, dice
from model.monster import createMonsterList
from tools.campaign_battery import prepare

ROOT = Path(__file__).resolve().parents[1]


class OpponentDefenses(unittest.TestCase):
    def test_wow_text_and_srd_saves(self):
        onyxia, dragon, ghoul = createMonsterList(
            ["Onyxia", "Adult Silver Dragon", "Ghoul"], str(ROOT / "actors" / "savedObjs") + os.sep
        )
        with patch("engine.dice.r.randint", return_value=10):
            self.assertFalse(dice.rollSave(onyxia, "Wisdom", 21))
            self.assertTrue(dice.rollSave(onyxia, "Wisdom", 22))
            self.assertFalse(dice.rollSave(dragon, "Constitution", 22))
        self.assertIn("Poison", ghoul.sheet_traits["immunities"])
        self.assertIn("Fire", onyxia.sheet_traits["resistances"])

    def test_hot_streak_ignores_resistance_only(self):
        grid = prepare(["Ilnar"], ["Fire Elemental", "Onyxia"], 45, True)
        (caster,) = grid.party
        elemental, dragon = grid.enemy
        self.assertEqual(combat.takeDmg(caster, elemental, 12, grid, "Fire"), 0)
        self.assertEqual(combat.takeDmg(caster, dragon, 12, grid, "Fire"), 12)
        self.assertEqual(combat.takeDmg(elemental, dragon, 12, grid, "Fire"), 6)
        features.apply(elemental, "Prone", caster, 1)
        self.assertFalse(features.effect(elemental, "Prone"))

    def test_evoker_does_not_recommend_fire_against_immunity_without_points(self):
        grid = prepare(["Ilnar"], ["Fire Elemental"], 45, True)
        (caster,) = grid.party
        caster.resources["Sorcery Points"] = 0
        choices, _ = combat.available_actions(caster, grid)
        bolt = next(c for c in choices if c.name == "Fire Bolt")
        self.assertEqual(bolt.mod, 0)
