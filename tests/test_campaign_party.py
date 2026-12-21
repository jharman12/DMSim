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

    def test_hunter_mark_transfer_keeps_remaining_duration_and_slot(self):
        hunter = self.team["Marksmanship Hunter (draft)"]
        self.assertTrue(self.use(hunter, "Hunter's Mark", self.a))
        hunter.resources["Hunter's Mark"] = 0
        before = hunter.spellSlots.copy()
        self.a.health = 0
        combat.finish_turn(hunter, self.grid)
        combat.begin_turn(hunter, self.grid)
        self.assertTrue(self.use(hunter, "Hunter's Mark", self.b))
        self.assertEqual(hunter.concentration_spell.remaining, 599)
        self.assertEqual(hunter.spellSlots, before)
        self.assertFalse(features.effect(self.a, "Hunter's Mark"))
        self.assertTrue(features.effect(self.b, "Hunter's Mark", hunter))
        end_concentration(hunter, self.grid)
        hunter.hasBonusAction = True
        self.assertTrue(self.use(hunter, "Hunter's Mark", self.b))
        self.assertEqual(hunter.spellSlots["1"], before["1"] - 1)

    def test_hunter_ensnares_on_hit_then_releases(self):
        hunter = self.team["Marksmanship Hunter (draft)"]
        with patch("engine.features.rollSave", return_value=True):
            self.assertTrue(self.use(hunter, "Ensnaring Strike", self.a))
        self.assertFalse(hunter.hasBonusAction)
        self.assertTrue(self.a.restrained)
        self.assertTrue(features.effect(self.a, "Slow"))
        before = self.a.health
        combat.begin_turn(self.a, self.grid)
        self.assertEqual(self.a.health, before - 4)
        end_concentration(hunter, self.grid)
        self.assertFalse(self.a.restrained)

    def test_smited_target_grants_advantage_and_spell_costs_only_on_hit(self):
        throbis = self.team["Throbis Warcroft"]
        self.grid.repositionActor(throbis, (5, 9))
        slots = throbis.spellSlots["2"]
        combat.attack_roll.return_value = 1
        self.assertTrue(self.use(throbis, "Shining Smite", self.a))
        self.assertEqual(throbis.spellSlots["2"], slots)
        self.assertTrue(throbis.hasBonusAction)
        combat.attack_roll.return_value = 18
        throbis.hasAction = True
        self.assertTrue(self.use(throbis, "Shining Smite", self.a))
        self.assertTrue(combat.attack_roll.call_args.kwargs["advantage"])
        self.assertEqual(throbis.spellSlots["2"], slots - 1)
        end_concentration(throbis, self.grid)
        self.assertFalse(features.effect(self.a, "Shining Smite"))

    def test_bond_halves_and_shares_even_with_temporary_hp(self):
        blood, ally = self.team["Le Stryge"], self.team["Dedun"]
        self.assertTrue(self.use(blood, "Warding Bond", ally))
        self.assertEqual(combat.takeDmg(self.a, ally, 11, self.grid, "Slashing"), 5)
        self.assertEqual(ally.health, ally.maxHealth - 5)
        self.assertEqual(blood.temp_hp, 2)
        self.grid.repositionActor(ally, self.grid._coord_list[-1])
        self.assertFalse(features.nearby(blood, ally, self.grid, 60))
        self.assertEqual(combat.takeDmg(self.a, ally, 11, self.grid), 11)
        self.assertFalse(features.effect(ally, "Warding Bond"))

    def test_spectral_weapon_repeats_without_recasting(self):
        blood = self.team["Le Stryge"]
        choice = combat.myAction(
            "Spiritual Weapon", "Sdmg", 1, 1, None, None, [(6, 8)], action_type="bonus_action"
        )
        self.assertTrue(combat.doAction(blood, self.grid, choice))
        slots = blood.spellSlots.copy()
        combat.finish_turn(blood, self.grid)
        combat.begin_turn(blood, self.grid)
        before = self.b.health
        self.assertTrue(self.use(blood, "Move and strike · Spiritual Weapon", self.b))
        self.assertLess(self.b.health, before)
        self.assertEqual(slots, blood.spellSlots)

    def test_masteries_and_savage_attacker(self):
        from engine import martial

        blood, dedun = self.team["Le Stryge"], self.team["Dedun"]
        combat.attack_roll.return_value = 1
        combat.resolve_strike(blood, self.a, blood.weaponList[0], self.grid)
        self.assertEqual(self.a.health, self.a.maxHealth - 4)
        with patch("engine.martial.rollDice", side_effect=[[1, 2], [6, 5], [1, 1]]) as rolls:
            self.assertEqual(martial.weapon_damage(blood, blood.weaponList[0], 2, 6, self.grid), 15)
            self.assertEqual(martial.weapon_damage(blood, blood.weaponList[0], 2, 6, self.grid), 10)
            self.assertEqual(rolls.call_count, 3)
        self.grid.repositionActor(dedun, (5, 9))
        combat.attack_roll.return_value = 17
        dedun.hasBonusAction = False
        combat.resolve_strike(dedun, self.a, dedun.weaponList[1], self.grid)
        self.assertEqual(self.b.health, self.b.maxHealth - 4)
        combat.resolve_strike(dedun, self.a, dedun.weaponList[1], self.grid)
        self.assertEqual(self.b.health, self.b.maxHealth - 4)
        with patch("engine.dice.rollSave", return_value=True):
            combat.resolve_strike(dedun, self.a, dedun.weaponList[0], self.grid)
        self.assertTrue(features.effect(self.a, "Prone"))

    def test_touch_of_the_grave_is_once_per_long_rest_and_heals_after_resistance(self):
        actor = self.team["Throbis Warcroft"]
        actor.health -= 20
        self.a.sheet_traits["resistances"] = ["Necrotic"]
        self.assertEqual(combat.takeDmg(actor, self.a, 2, self.grid, "Cold"), 8)
        self.assertEqual(actor.health, actor.maxHealth - 14)
        features.rest(actor)
        self.assertEqual(combat.takeDmg(actor, self.a, 2, self.grid, "Cold"), 2)
        features.rest(actor, long=True)
        self.assertEqual(actor.resources["Touch of the Grave"], 1)

    def test_forsaken_advantage_only_for_charm_and_fear(self):
        from engine.dice import rollSave

        actor = self.team["Throbis Warcroft"]
        with patch("engine.dice.r.randint", return_value=1):
            for condition in ("Charmed", "Frightened"):
                self.assertFalse(rollSave(actor, "Wisdom", 7, self.grid, condition=condition))
            self.assertTrue(rollSave(actor, "Wisdom", 7, self.grid, condition="Stunned"))

    def test_fresh_reset_removes_both_maximum_hp_buffs(self):
        blood = self.team["Le Stryge"]
        normal = blood.maxHealth
        blood.maxHealth += 15
        features.apply(blood, "Vampiric Blood", blood, 10, "concentration", 10)
        features.apply(blood, "Aid", blood, 4800, "start", 5)
        combat.reset_actor(blood)
        self.assertEqual((blood.health, blood.maxHealth), (normal, normal))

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
