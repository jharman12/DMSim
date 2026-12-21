"""Check chapter metadata and casts through the same route used in encounters."""

import json
import os
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import combat, features
from engine.size_utils import get_actor_anchor
from model.character_builder import EXAMPLES, quick_build
from model.map import Map
from model.player import createPartyList
from model.warcraft_spells import SPELLS, SUPPLEMENT


class ChapterSpells(unittest.TestCase):
    def test_catalog_coverage_and_parseable_dice(self):
        self.assertEqual(
            Counter(s["group"] for s in SPELLS.values()),
            {
                "Death Knight": 10,
                "Demon Hunter": 13,
                "Druid": 9,
                "Evoker": 16,
                "Hunter": 3,
                "Mage": 4,
                "Paladin": 3,
                "Priest": 6,
                "Warlock": 3,
            },
        )
        for name, spell in {**SPELLS, **SUPPLEMENT}.items():
            with self.subTest(name=name):
                if spell["combat"] == "n":
                    self.assertTrue(spell["manual"])
                elif name != "Death Grip":
                    for term in spell["dice"]:
                        self.assertRegex(term, r"^\d+(?:d\d+)?$")
        self.assertEqual(SPELLS["Death Grip"]["time"], "1 Bonus Action")
        self.assertEqual(SPELLS["Frostscythe"]["area"], "cone 20 ft")

    def encounter(self, caster, level=5, spells=()):
        team = {caster: EXAMPLES[caster] if caster in EXAMPLES else quick_build(caster, level)}
        if spells:
            team[caster]["known_spells"] = list(spells)
        team.update({k: quick_build("warrior.arms", 5) for k in ("A", "B")})
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "newChars.json").write_text(json.dumps(team))
            self.caster, self.a, self.b = createPartyList(list(team), folder + os.sep)
        self.grid = Map(20, [], [])
        self.grid.party = [self.caster]
        self.grid.enemy = [self.a, self.b]
        for actor, coord in [(self.caster, (4, 4)), (self.a, (4, 12)), (self.b, (4, 14))]:
            self.grid.repositionActor(actor, coord)

    def cast(self, name, *targets):
        choice = SimpleNamespace(
            name=name, moveCoord=None, targets=[get_actor_anchor(a, self.grid) for a in targets]
        )
        return combat.castSpellTurn(self.caster, choice, self.grid)

    def test_failed_save_slow_and_successful_save_half_only(self):
        self.encounter("Throbis Warcroft")
        # Isolate the spell from Throbis's independently tested once-per-rest rider.
        self.caster.resources["Touch of the Grave"] = 0
        with (
            patch("engine.dice.rollSave", side_effect=[True, False]),
            patch("engine.combat.rollDice", return_value=[3, 3, 3]),
        ):
            self.assertTrue(self.cast("Frostscythe", self.a, self.b))
        self.assertEqual(self.a.health, self.a.maxHealth - 9)
        self.assertEqual(self.b.health, self.b.maxHealth - 4)
        self.assertIsNone(features.effect(self.b, "Frostscythe"))
        features.begin(self.a, self.grid)
        self.assertEqual(self.a.speed, 20)
        self.assertEqual(features.effect(self.a, "Frostscythe").remaining, 10)
        self.assertFalse(self.cast("Frostscythe", self.a))

    def test_death_grip_respects_walls_without_spending_target_movement(self):
        for wall, expected in [(False, (4, 6)), (True, (4, 10))]:
            self.encounter("Dedun")
            if wall:
                self.grid.walls.add((4, 8))
            with patch("engine.dice.rollSave", return_value=True):
                self.assertTrue(self.cast("Death Grip", self.a))
            self.assertEqual(get_actor_anchor(self.a, self.grid), expected)
            self.assertEqual(self.a.speed, 30)

    def test_decay_curse_requires_failed_save_and_expires_on_caster_turn(self):
        self.encounter("Le Stryge")
        with patch("engine.dice.rollSave", side_effect=[True, False]):
            self.assertTrue(self.cast("Death and Decay", self.a, self.b))
        self.assertIsNone(features.effect(self.b, "Death and Decay"))
        features.end(self.caster, self.grid)
        features.end(self.a, self.grid)
        self.assertTrue(features.effect(self.a, "Death and Decay", self.caster))
        features.end(self.caster, self.grid)
        self.assertIsNone(features.effect(self.a, "Death and Decay"))

    def test_azure_strike_rolls_attacks_independently_for_one_slot(self):
        self.encounter("Ilnar")
        count = self.caster.spellSlots["1"]
        with (
            patch("engine.combat.attack_roll", side_effect=[20, 1]),
            patch("engine.combat.rollDice", return_value=[2, 2, 2, 2]) as dice,
        ):
            self.assertTrue(self.cast("Azure Strike", self.a, self.b))
        dice.assert_called_once_with(4, 6, self.grid)
        self.assertEqual(self.a.health, self.a.maxHealth - 8)
        self.assertTrue(features.effect(self.a, "Azure Strike"))
        self.assertEqual(self.b.health, self.b.maxHealth)
        self.assertIsNone(features.effect(self.b, "Azure Strike"))
        self.assertEqual(self.caster.spellSlots["1"], count - 1)

    def test_living_flame_heals_ally_without_attack(self):
        self.encounter("Ilnar")
        self.grid.party.append(self.grid.enemy.pop(0))
        self.a.health -= 12
        with (
            patch("engine.combat.attack_roll", side_effect=AssertionError),
            patch("engine.dice.rollDice", return_value=[4, 5]),
        ):
            self.assertTrue(self.cast("Living Flame", self.a))
        self.assertEqual(self.a.health, self.a.maxHealth - 3)

    def test_fiery_brand_resistance_is_source_specific_and_ends_on_save(self):
        self.encounter("demon_hunter.vengeance")
        with patch("engine.dice.rollSave", return_value=True):
            self.assertTrue(self.cast("Fiery Brand", self.a))
        self.assertEqual(features.mitigate(self.a, self.caster, self.grid, "Cold", 9), 4)
        self.assertEqual(features.mitigate(self.b, self.caster, self.grid, "Cold", 9), 9)
        with patch("engine.dice.rollSave", return_value=False):
            features.end(self.a, self.grid)
        self.assertEqual(features.mitigate(self.a, self.caster, self.grid, "Cold", 9), 9)

    def test_sigil_pulses_once_even_after_successful_initial_save(self):
        self.encounter("demon_hunter.havoc")
        with patch("engine.dice.rollSave", return_value=False):
            self.assertTrue(self.cast("Sigil of Flame", self.a))
        with (
            patch("engine.dice.rollSave", return_value=True),
            patch("engine.dice.rollDice", return_value=[6]),
        ):
            features.begin(self.a, self.grid)
            features.end(self.a, self.grid)
            features.begin(self.a, self.grid)
        self.assertEqual(self.b.health, self.b.maxHealth - 6)
        self.assertEqual(self.caster.health, self.caster.maxHealth)

    def test_mending_only_activates_on_damage_and_jumps_to_other_ally(self):
        self.encounter("priest.discipline")
        self.grid.party.append(self.grid.enemy.pop(0))
        self.a.health -= 10
        before = self.a.health
        self.assertTrue(self.cast("Prayer of Mending", self.a))
        self.assertEqual(self.a.health, before)
        with patch("engine.dice.rollDice", return_value=[5]):
            combat.takeDmg(self.b, self.a, 4, self.grid, "Force")
        self.assertEqual(self.a.health, before + 4)
        self.assertIsNone(features.effect(self.a, "Prayer of Mending"))
        self.assertEqual(features.effect(self.caster, "Prayer of Mending").value, 4)

    def test_shattering_star_expires_at_source_start(self):
        self.encounter("evoker.devastation", 9)
        with patch("engine.combat.attack_roll", return_value=16):
            self.assertTrue(self.cast("Shattering Star", self.a))
        self.assertTrue(features.effect(self.a, "Shattering Star"))
        features.end(self.caster, self.grid)
        features.begin(self.caster, self.grid)
        self.assertIsNone(features.effect(self.a, "Shattering Star"))

    def test_glaive_bounces_only_after_first_hit(self):
        for natural, hits in [(1, 0), (15, 2)]:
            self.encounter("demon_hunter.havoc")
            with (
                patch("engine.combat.attack_roll", return_value=natural) as attempts,
                patch("engine.combat.takeDmg", return_value=5) as damage,
            ):
                self.assertTrue(self.cast("Throw Glaive", self.a))
                self.assertEqual(attempts.call_count, max(1, hits))
                self.assertEqual(damage.call_count, hits)
                if hits:
                    self.assertEqual([c.args[1] for c in damage.call_args_list], [self.a, self.b])
                    for call in damage.call_args_list:
                        self.assertEqual(call.args[4], "Slashing")
                        self.assertEqual(call.kwargs["extras"][0][1], "Fire")

    def test_curse_of_agony_deals_damage_on_final_successful_save(self):
        self.encounter("warlock.affliction", spells=["Curse of Agony"])
        with (
            patch("engine.dice.rollSave", side_effect=[True, True, False]),
            patch("engine.dice.rollDice", side_effect=[[3], [4], [7]]) as dice,
        ):
            self.assertTrue(self.cast("Curse of Agony", self.a))
            for _ in range(3):
                features.end(self.a, self.grid)
        self.assertEqual(self.a.health, self.a.maxHealth - 14)
        self.assertEqual([c.args[1] for c in dice.call_args_list], [4, 6, 8])
        self.assertIsNone(features.effect(self.a, "Curse of Agony"))

    def test_holy_nova_heals_and_harms_by_side(self):
        self.encounter("priest.holy", 7, spells=["Holy Nova"])
        self.grid.party.append(self.grid.enemy.pop(0))
        self.a.health -= 12
        with (
            patch("engine.dice.rollSave", return_value=False),
            patch("engine.dice.rollDice", side_effect=[[3] * 5, [2] * 3]),
        ):
            self.assertTrue(self.cast("Holy Nova", self.a, self.b))
        self.assertEqual(self.a.health, self.a.maxHealth - 6)
        self.assertEqual(self.b.health, self.b.maxHealth - 7)

    def test_scorching_ray_rolls_each_attack_and_preserves_repeated_targets(self):
        self.encounter("Ilnar")
        with (
            patch("engine.combat.attack_roll", side_effect=[1, 15, 20]),
            patch("engine.combat.rollDice", side_effect=[[3, 4], [2, 3, 4, 5]]) as dice,
        ):
            self.assertTrue(self.cast("Scorching Ray", self.a, self.a, self.b))
        self.assertEqual(self.a.health, self.a.maxHealth - 7)
        self.assertEqual(self.b.health, self.b.maxHealth - 14)
        self.assertEqual([c.args[0] for c in dice.call_args_list], [2, 4])
        self.assertEqual(self.caster.spellSlots["2"], 2)

    def test_bless_is_replaced_by_shield_of_faith_and_breaks_on_failed_save(self):
        self.encounter("Dedun")
        self.grid.party.append(self.grid.enemy.pop(0))
        heal = SimpleNamespace(name="Bless", moveCoord=None, targets=[get_actor_anchor(self.a, self.grid)])
        self.assertTrue(combat.healSpellTurn(self.caster, heal, self.grid))
        self.assertTrue(features.effect(self.a, "Bless", self.caster))
        self.assertTrue(features.effect(self.caster, "Bless", self.caster))
        self.assertIsNone(features.effect(self.b, "Bless"))
        combat.finish_turn(self.caster, self.grid)
        combat.begin_turn(self.caster, self.grid)
        heal.name = "Shield of Faith"
        self.assertTrue(combat.healSpellTurn(self.caster, heal, self.grid))
        self.assertIsNone(features.effect(self.a, "Bless"))
        self.assertIsNone(features.effect(self.caster, "Bless"))
        self.assertFalse(combat._attack_hits(self.a, 11, self.a.ac - 11, self.grid))
        with patch("engine.persistent.rollSave", return_value=True):
            combat.takeDmg(self.b, self.caster, 5, self.grid, "Force")
        self.assertIsNone(features.effect(self.a, heal.name))
        self.assertTrue(combat._attack_hits(self.a, 11, self.a.ac - 11, self.grid))

    def test_aid_increases_both_hp_values_without_stacking(self):
        self.encounter("Throbis Warcroft")
        self.grid.party.append(self.grid.enemy.pop(0))
        original = self.a.maxHealth
        self.a.health -= 8
        heal = SimpleNamespace(name="Aid", moveCoord=None, targets=[get_actor_anchor(self.a, self.grid)])
        for _ in range(2):
            self.assertTrue(combat.healSpellTurn(self.caster, heal, self.grid))
            self.assertEqual(self.a.maxHealth, original + 5)
            self.assertEqual(self.a.health, original - 3)
            combat.finish_turn(self.caster, self.grid)
        self.assertEqual(self.b.maxHealth, original)

    def test_thunderclap_scales_hits_adjacent_ally_and_saves_negate(self):
        self.encounter("Ilnar")
        self.grid.party.append(self.grid.enemy.pop(0))
        self.grid.repositionActor(self.a, (4, 6))
        self.grid.repositionActor(self.b, (4, 2))
        with (
            patch("engine.dice.rollSave", side_effect=[True, False]),
            patch("engine.combat.rollDice", return_value=[3, 4]) as dice,
        ):
            self.assertTrue(self.cast("Thunderclap", self.b))
        dice.assert_called_once_with(2, 6, self.grid)
        self.assertEqual(self.a.health, self.a.maxHealth - 7)
        self.assertEqual(self.b.health, self.b.maxHealth)

    def test_vengeance_and_spikes_protect_then_expire(self):
        self.encounter("demon_hunter.vengeance", 9)
        a = self.caster
        self.grid.repositionActor(self.a, (4, 6))
        base_hp = a.maxHealth
        self.assertTrue(self.cast("Metamorphosis", a))
        self.assertEqual((a.health, a.maxHealth), (base_hp + 5, base_hp + 5))
        self.assertFalse(combat._attack_hits(a, 10, a.ac - 10, self.grid))
        combat.finish_turn(a, self.grid)
        combat.begin_turn(a, self.grid)
        self.assertTrue(self.cast("Demon Spikes", a))
        self.assertFalse(combat._attack_hits(a, 10, a.ac - 8, self.grid))
        features.on_strike(self.a, a, self.a.weaponList[0], self.grid, False, False)
        self.assertEqual(self.a.health, self.a.maxHealth - 10)
        for _ in range(10):
            features.end(a, self.grid)
        self.assertEqual(a.maxHealth, base_hp)
        self.assertEqual(a.health, base_hp)
        self.assertTrue(combat._attack_hits(a, 10, a.ac - 10, self.grid))

    def test_fel_rush_movement_crossing_each_creature_once(self):
        self.encounter("demon_hunter.havoc")
        self.assertTrue(self.cast("Fel Rush", self.caster))
        self.assertEqual(self.caster.speed, 60)
        with (
            patch("engine.dice.rollSave", return_value=True),
            patch("engine.dice.rollDice", return_value=[4, 6]),
        ):
            self.assertTrue(self.grid.moveActor(self.caster, (4, 10)))
            self.assertTrue(self.grid.moveActor(self.caster, (4, 8)))
            self.assertTrue(self.grid.moveActor(self.caster, (4, 10)))
        self.assertEqual(self.a.health, self.a.maxHealth - 10)
        self.assertTrue(self.a.reaction)
        combat.finish_turn(self.caster, self.grid)
        self.assertEqual(self.caster.speed, 30)
        self.assertIsNone(features.effect(self.caster, "Fel Rush"))

    def test_eye_beam_initial_cone_does_not_turn_into_a_stationary_zone(self):
        self.encounter("demon_hunter.havoc")
        with (
            patch("engine.dice.rollSave", return_value=False),
            patch("engine.combat.rollDice", return_value=[5, 5, 5]),
        ):
            self.assertTrue(self.cast("Eye Beam", self.a))
        self.assertEqual(self.a.health, self.a.maxHealth - 7)
        self.assertEqual(self.caster.concentration_spell.spell_name, "Eye Beam")
        self.assertFalse(self.grid.persistent_spells)

    def test_devourer_treats_force_ones_and_twos_as_threes(self):
        self.encounter("demon_hunter.devourer", 9)
        self.assertTrue(self.cast("Metamorphosis", self.caster))
        combat.finish_turn(self.caster, self.grid)
        combat.begin_turn(self.caster, self.grid)
        with (
            patch("engine.dice.rollSave", return_value=True),
            patch("engine.dice.rollDice", return_value=[1, 2, 3, 4]),
        ):
            self.assertTrue(self.cast("Consume Soul", self.a))
        self.assertEqual(self.a.health, self.a.maxHealth - 13)
        self.assertEqual(self.caster.temp_hp, 6)

    def test_regrowth_counts_actual_healing_then_stops(self):
        self.encounter("druid.restoration", spells=["Regrowth"])
        self.grid.party.append(self.grid.enemy.pop(0))
        self.a.health -= 30
        with patch("engine.dice.rollDice", side_effect=[[6, 6, 6], [6]]):
            self.assertTrue(self.cast("Regrowth", self.a))
            features.begin(self.caster, self.grid)
            features.begin(self.caster, self.grid)
        self.assertEqual(self.a.health, self.a.maxHealth - 6)
        self.assertIsNone(self.caster.concentration_spell)

    def test_failed_counterspell_save_prevents_rays_and_refunds_caster_slot(self):
        self.encounter("Ilnar")
        self.a.spells["Counterspell"] = self.caster.spells["Counterspell"].copy()
        self.a.spellSlots["3"] = 1
        before = self.caster.spellSlots["2"]
        with (
            patch("engine.combat.rollSave", return_value=True),
            patch("engine.combat.attack_roll", side_effect=AssertionError),
        ):
            self.assertTrue(self.cast("Scorching Ray", self.a))
        self.assertEqual(self.caster.spellSlots["2"], before)
        self.assertEqual(self.a.spellSlots["3"], 0)
        self.assertEqual(self.a.reaction, 0)
        self.assertEqual(self.a.health, self.a.maxHealth)

    def test_consecration_follows_caster_and_ends_with_concentration(self):
        from engine.persistent import end_concentration

        self.encounter("paladin.holy", spells=["Consecration"])
        self.assertTrue(self.cast("Consecration", self.caster))
        with patch("engine.dice.rollDice", return_value=[6]):
            features.begin(self.a, self.grid)
            self.assertEqual(self.a.health, self.a.maxHealth)
            self.grid.repositionActor(self.caster, (4, 10))
            features.begin(self.a, self.grid)
            end_concentration(self.caster, self.grid)
            features.begin(self.a, self.grid)
            self.assertEqual(self.a.health, self.a.maxHealth - 6)

    def test_dream_flight_heals_once_per_ally_during_walk(self):
        self.encounter("evoker.preservation", 9)
        self.grid.party.append(self.grid.enemy.pop(0))
        self.a.health -= 30
        self.assertTrue(self.cast("Dream Flight", self.caster))
        self.assertEqual(self.caster.speed, 60)
        with patch("engine.dice.rollDice", return_value=[3] * 5) as dice:
            for coord in [(4, 10), (4, 8), (4, 10)]:
                self.assertTrue(self.grid.moveActor(self.caster, coord))
        dice.assert_called_once_with(5, 4, self.grid)
        self.assertEqual(self.a.health, self.a.maxHealth - 15)

    def test_breath_of_eons_curse_expires_on_caster_start(self):
        self.encounter("evoker.augmentation", 9)
        self.assertTrue(self.cast("Breath of Eons", self.caster))
        self.assertTrue(self.grid.moveActor(self.caster, (4, 10)))
        self.assertTrue(features.effect(self.a, "Temporal Wounds", self.caster))
        combat.finish_turn(self.caster, self.grid)
        combat.begin_turn(self.caster, self.grid)
        self.assertIsNone(features.effect(self.a, "Temporal Wounds"))
        self.assertEqual(self.caster.speed, 60)

    def test_apotheosis_empowers_without_changing_character_sheet(self):
        from model.warcraft_spells import empower

        self.encounter("priest.holy", 17, spells=["Apotheosis", "Cure Wounds"])
        self.assertTrue(self.cast("Apotheosis", self.caster))
        self.assertEqual(self.caster.speed, 90)
        base = self.caster.spells["Cure Wounds"]
        boosted = empower(self.caster, "Cure Wounds", base)
        self.assertEqual(boosted["dice"].count("2d8"), 3)
        self.assertEqual(base["dice"].count("2d8"), 1)
        self.assertEqual(boosted["lvl"], 1)
