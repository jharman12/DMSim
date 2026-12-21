"""Evoker support spells use map geometry, real slots, and caster-owned timers."""

import json
import os
import pickle
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import combat, evoker, features
from engine.persistent import end_concentration
from engine.size_utils import get_actor_anchor
from model.character_builder import quick_build
from model.map import Map
from model.player import createPartyList


class EvokerSupport(unittest.TestCase):
    def setUp(self):
        self.encounter(5)

    def encounter(self, level):
        spells = [evoker.BREATH, evoker.BLOSSOM, evoker.SCALES, evoker.DILATION, evoker.RESCUE]
        records = {"Caster": dict(quick_build("evoker.preservation", level), known_spells=spells)}
        records.update({key: quick_build("warrior.arms", 5) for key in ("First", "Second", "Enemy")})
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "newChars.json").write_text(json.dumps(records))
            self.hero, self.ally, self.other, self.enemy = createPartyList(list(records), folder + os.sep)
        grid = self.grid = Map(20, [], [])
        grid.party = [self.hero, self.ally, self.other]
        grid.enemy = [self.enemy]
        for actor, point in zip(grid.party + grid.enemy, ((4, 4), (4, 6), (4, 8), (5, 7))):
            grid.repositionActor(actor, point)

    def choice(self, name, point):
        cost = "action" if name == evoker.BREATH else "bonus_action"
        return combat.myAction(name, "feature", 0, 1, (4, 4), (4, 4), [point], action_type=cost)

    def test_level_five_feature_list_and_blossom_timing(self):
        self.ally.health -= 7
        combat.begin_turn(self.hero, self.grid)
        choices, _ = combat.available_actions(self.hero, self.grid)
        options = {c.name: c for c in choices if c.type == "feature"}
        self.assertIn(evoker.BREATH, options)
        self.assertIn(evoker.SCALES, options)
        self.assertNotIn(evoker.RESCUE, options)
        self.assertNotIn(evoker.BLOSSOM, self.hero.manual_spells)
        self.assertTrue(combat.doAction(self.hero, self.grid, options[evoker.BLOSSOM]))
        self.assertFalse(self.hero.hasBonusAction)
        self.assertTrue(self.hero.hasAction)
        self.assertEqual(self.hero.spellSlots["3"], 1)
        self.assertEqual(self.ally.health, self.ally.maxHealth - 7)
        combat.finish_turn(self.hero, self.grid)
        self.assertEqual(self.ally.health, self.ally.maxHealth - 2)
        combat.begin_turn(self.hero, self.grid)
        self.assertEqual(self.hero.concentration_spell.remaining, 9)
        end_concentration(self.hero, self.grid)
        combat.finish_turn(self.hero, self.grid)
        self.assertEqual(self.ally.health, self.ally.maxHealth - 2)

    @patch("engine.evoker.rollDice", return_value=[3, 4])
    def test_dream_breath_aimed_cone(self, _):
        for actor in self.grid.party + self.grid.enemy:
            actor.health -= 10
        hero_hp, enemy_hp = self.hero.health, self.enemy.health
        self.assertFalse(evoker.execute(self.hero, self.grid, self.choice(evoker.BREATH, (4, 4))))
        aim, value = evoker.choose_target(self.hero, self.grid, evoker.BREATH)
        self.assertEqual(value, 14)
        self.assertTrue(evoker.execute(self.hero, self.grid, self.choice(evoker.BREATH, aim)))
        self.assertEqual(self.ally.health, self.ally.maxHealth - 3)
        self.assertEqual(self.other.health, self.other.maxHealth - 3)
        self.assertEqual(self.hero.health, hero_hp)
        self.assertEqual(self.enemy.health, enemy_hp)
        self.assertTrue(self.hero._slot_spent)

    @patch("engine.evoker.rollDice", return_value=[2])
    def test_scales_trigger_and_concentration_loss(self, _):
        self.assertTrue(evoker.execute(self.hero, self.grid, self.choice(evoker.SCALES, (4, 6))))
        self.assertEqual(evoker.ac_bonus(self.ally), 1)
        for _ in range(5):
            evoker.on_strike(self.enemy, self.ally, self.enemy.weaponList[0], self.grid, False, False)
        self.assertEqual(self.enemy.health, self.enemy.maxHealth - 10)
        self.assertEqual(evoker.ac_bonus(self.ally), 0)
        self.assertIsNone(self.hero.concentration_spell)
        self.hero._slot_spent = False
        self.assertTrue(evoker.execute(self.hero, self.grid, self.choice(evoker.SCALES, (4, 6))))
        end_concentration(self.hero, self.grid)
        self.assertFalse(evoker.ac_bonus(self.ally))

    def test_blossom_remaining_budget_survives_save(self):
        self.ally.health -= 18
        self.other.health -= 20
        point, value = evoker.choose_target(self.hero, self.grid, evoker.BLOSSOM)
        self.assertNotIn(point, ((4, 4), (4, 6), (4, 8), (5, 7)))
        self.assertGreater(value, 0)
        choice = self.choice(evoker.BLOSSOM, point)
        self.assertTrue(evoker.execute(self.hero, self.grid, choice))
        evoker.end(self.hero, self.grid)
        self.assertEqual(self.hero.concentration_spell.budget, 10)
        saved = pickle.loads(pickle.dumps(self.grid))
        evoker.end(saved.party[0], saved)
        self.assertIsNone(saved.party[0].concentration_spell)
        self.assertEqual(saved.party[1].health, self.ally.health + 5)
        self.assertEqual(self.hero.concentration_spell.budget, 10)

    def test_time_dilation_separate_rolls_and_direct_loss(self):
        self.encounter(7)
        hero = self.hero
        hero.reaction_mode = "Never"
        self.assertEqual(evoker.mitigate(self.enemy, self.ally, self.grid, "Cold", 24), 24)
        hero.reaction_mode = "Automatic"
        with patch("engine.evoker.rollDice", side_effect=[[4] * 4, [1] * 4, [7]]):
            self.assertEqual(evoker.mitigate(self.enemy, self.ally, self.grid, "Cold", 24), 8)
            self.assertEqual(hero.reaction, 0)
            self.assertEqual(hero.spellSlots["4"], 0)
            self.ally.temp_hp = 10
            evoker.end(self.ally, self.grid)
            self.assertFalse(features.effect(self.ally, evoker.DILATION))
            self.assertEqual(self.ally.health, self.ally.maxHealth - 4)
            self.assertEqual(self.ally.temp_hp, 10)

    def test_rescue_checks_both_landings_before_spending(self):
        self.encounter(9)
        self.other.health -= 5
        choice = self.choice(evoker.RESCUE, (6, 10))
        for index in self.grid.neighbors((6, 10)):
            self.grid.walls.add(self.grid._coord_list[index])
        before = dict(self.hero.spellSlots)
        self.assertFalse(evoker.execute(self.hero, self.grid, choice))
        self.assertEqual(before, self.hero.spellSlots)
        self.grid.walls.clear()
        self.assertTrue(evoker.execute(self.hero, self.grid, choice))
        self.assertEqual(get_actor_anchor(self.hero, self.grid), (6, 10))
        self.assertTrue(features.nearby(self.hero, self.other, self.grid, 5))
        self.assertEqual(get_actor_anchor(self.ally, self.grid), (4, 6))
