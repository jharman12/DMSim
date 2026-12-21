"""Campaign-character regression scenarios with fixed hit and damage rolls."""

import copy
import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import combat, features
from engine.persistent import end_concentration
from engine.size_utils import get_actor_anchor
from model.character_builder import EXAMPLES, quick_build
from model.Interactive.interactiveEncounter import interactiveEncounter
from model.map import Map
from model.player import createPartyList
from model.Simulation.encounterSim import Encounter


def fixed(count, sides, *args, **kwargs):
    return [4] * count


class CampaignParty(unittest.TestCase):
    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(213)
        rows = dict(EXAMPLES)
        rows.update({k: quick_build("warrior.arms", 5) for k in ("Left", "Right")})
        rows["Frost"] = quick_build("death_knight.frost", 5)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "newChars.json").write_text(json.dumps(rows))
            self.team = {a.name: a for a in createPartyList(list(rows), folder + os.sep)}
        self.a, self.b = self.team.pop("Left"), self.team.pop("Right")
        self.grid = Map(20, [], [])
        self.grid.party, self.grid.enemy = list(self.team.values()), [self.a, self.b]
        for i, actor in enumerate(self.grid.party):
            self.grid.repositionActor(actor, (4, 4 + 2 * i))
        self.grid.repositionActor(self.a, (6, 8))
        self.grid.repositionActor(self.b, (6, 10))
        for module in ("engine.features", "engine.combat", "engine.dice", "engine.martial"):
            self.enterContext(patch(module + ".rollDice", side_effect=fixed))
        self.enterContext(patch("engine.combat.attack_roll", return_value=15))

    def use(self, actor, name, target=None):
        choice = next(c for c in features.choices(actor, self.grid) if c.name == name)
        if target:
            choice.targets = [get_actor_anchor(target, self.grid)]
        return combat.doAction(actor, self.grid, choice)

    def test_blood_free_then_paid_rune_strike_heals_only_damage_dealt(self):
        blood = self.team["Le Stryge"]
        self.assertEqual(blood.temp_hp, 7)
        blood.health -= 15
        self.a.sheet_traits["resistances"] = ["Necrotic"]
        slots = blood.spellSlots.copy()
        combat.resolve_strike(blood, self.a, blood.weaponList[0], self.grid)
        self.assertEqual(blood.health, blood.maxHealth - 11)
        self.assertEqual(blood.resources["Rune Strike"], 0)
        self.assertEqual(blood.resources["Runic Power"], 1)
        self.assertEqual(blood.spellSlots, slots)
        self.assertFalse(blood.hasBonusAction)
        combat.finish_turn(blood, self.grid)
        combat.begin_turn(blood, self.grid)
        combat.resolve_strike(blood, self.b, blood.weaponList[0], self.grid)
        self.assertEqual(blood.spellSlots["1"], slots["1"] - 1)
        self.assertEqual(blood.resources["Runic Power"], 0)
        self.assertEqual(blood.health, blood.maxHealth - 3)

    def test_unholy_bonus_once_and_curse_consumed_by_one_save(self):
        dk = self.team["Dedun"]
        first = features.on_strike(dk, self.a, dk.weaponList[0], self.grid, False, False)
        self.assertIn((3, "Necrotic"), first)
        self.assertIn((8, "Necrotic"), first)
        self.assertFalse(features.on_strike(dk, self.b, dk.weaponList[0], self.grid, False, False))
        self.assertTrue(features.effect(self.a, "Unholy curse", dk))
        with patch("engine.dice.r.randint", return_value=12):
            self.assertTrue(combat.rollSave(self.a, "Dexterity", 10, self.grid))
            self.assertFalse(combat.rollSave(self.a, "Dexterity", 10, self.grid))

    def test_frost_requires_a_weapon_and_splash_excludes_allies(self):
        bare, equipped = self.team["Throbis Warcroft"], self.team["Frost"]
        self.assertIsNone(bare.rune_weapon)
        features.on_strike(bare, self.a, bare.weaponList[0], self.grid, False, False)
        self.assertEqual(bare.resources["Runic Power"], 2)
        self.assertEqual(self.b.health, self.b.maxHealth)
        self.grid.repositionActor(bare, (5, 9))
        bonus = features.on_strike(equipped, self.a, equipped.weaponList[0], self.grid, False, False)
        self.assertIn((8, "Cold"), bonus)
        self.assertEqual(self.b.health, self.b.maxHealth - 8)
        self.assertEqual(bare.health, bare.maxHealth)

    def test_death_coil_heals_only_undead_and_uses_bonus_without_slot(self):
        dk = self.team["Dedun"]
        blood = self.team["Le Stryge"]
        blood.health -= 20
        slots = dk.spellSlots.copy()
        self.assertFalse(self.use(dk, "Death Coil heal 2d8", self.team["Ilnar"]))
        self.assertTrue(self.use(dk, "Death Coil heal 2d8", blood))
        self.assertEqual(dk.resources["Death Coil"], 2)
        self.assertEqual(blood.health, blood.maxHealth - 12)
        self.assertFalse(dk.hasBonusAction)
        self.assertTrue(dk.hasAction)
        self.assertEqual(dk.spellSlots, slots)

    def test_evoker_innate_bonus_action_and_levelled_spell(self):
        caster = self.team["Ilnar"]
        self.assertTrue(self.use(caster, "Innate Sorcery"))
        self.assertFalse(caster.hasBonusAction)
        self.assertEqual(caster.resources["Innate Sorcery"], 1)
        attack = combat.myAction("Living Flame", "Sdmg", 1, 1, None, None, [(6, 8)])
        self.assertTrue(combat.doAction(caster, self.grid, attack))
        combat.attack_roll.assert_called_once_with(caster, self.grid, advantage=True)
        self.assertEqual(caster.spellSlots["1"], 3)
        self.assertFalse(caster.hasAction)
        self.assertTrue(features.effect(self.a, "Burning", caster))
        self.assertFalse(combat.doAction(caster, self.grid, attack))

    def test_mark_bonus_on_reaction_once_then_concentration_ends(self):
        hunter = next(a for a in self.grid.party if "hunter.marksmanship" in a.builds)
        self.grid.repositionActor(hunter, (5, 9))
        hunter.weaponList.append(self.team["Frost"].weaponList[0])
        self.assertTrue(self.use(hunter, "Hunter's Mark", self.a))
        self.assertEqual(hunter.resources["Hunter's Mark"], 2)
        with patch("engine.combat.takeDmg", return_value=1) as damage:
            combat.takeReaction(hunter, self.grid, self.a)
            combat.takeReaction(hunter, self.grid, self.a)
            damage.assert_called_once()
            self.assertIn((4, "Force"), damage.call_args.kwargs["extras"])
        self.assertEqual(hunter.reaction, 0)
        end_concentration(hunter, self.grid)
        self.assertIsNone(features.effect(self.a, "Hunter's Mark", hunter))

    def test_interactive_turn_and_batch_session_are_independent(self):
        live = interactiveEncounter([self.team["Dedun"]], [], [self.a], 20, "")
        live.preCombat(None)
        live.map.graphicsViewer = Mock()
        live.map.combatLog = Mock()
        live.sortedInitList = dict.fromkeys(live.party2List + live.enemy2List, 1)
        active, grid, choices, _ = live.calcTurn()
        self.assertIs(active, self.team["Dedun"])
        self.assertTrue(any(c.name.startswith("Death Coil") for c in choices))
        before = copy.deepcopy((active.resources, active.spellSlots, active.health))
        with patch.object(Encounter, "printEncounterStats"):
            trial = Encounter(live.party2List, [], live.enemy2List, 1, prepared_map=grid)
        self.assertEqual((active.resources, active.spellSlots, active.health), before)
        self.assertIn(trial.winners[0][2], ("Party", "Enemy"))
