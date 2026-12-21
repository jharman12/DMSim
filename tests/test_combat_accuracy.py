"""Scripted rolls for combat math, turn costs and old player records."""

from types import SimpleNamespace
import unittest

from engine import combat, companions, dice, features, martial
from model.map import Map
from unittest.mock import patch
from engine.persistent import create_persistent_spell, tick_persistent_spells
from model.player import Player
from model.weapon import WeaponNew


def hero(classes):
    stats = dict.fromkeys(
        ("Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma"), 12
    )
    blade = WeaponNew("Blade", "Melee", 5, 3, "d6", 2, 3)
    return Player("Tester", sum(classes.values()), 15, 100, stats, {}, [blade], classes)


class CombatAccuracy(unittest.TestCase):
    def setUp(self):
        self.target = hero({"Fighter": 1})
        self.grid = SimpleNamespace(persistent_spells=[], arrayCenters={(0, 0): self.target})
        self.natural = 15
        dice.set_roll_provider(lambda n, sides, *_: [self.natural if sides == 20 else 2] * n)
        self.addCleanup(dice.clear_roll_provider)

    def strike(self, actor):
        combat.resolve_strike(actor, self.target, actor.weaponList[0], self.grid)

    def test_base_damage_critical_and_miss(self):
        fighter = hero({"Fighter": 1})
        self.strike(fighter)
        self.assertEqual(self.target.health, 93)
        self.natural = 20
        self.target.ac = 50
        self.strike(fighter)
        self.assertEqual(self.target.health, 82)
        self.natural = 1
        self.target.ac = 1
        self.strike(fighter)
        self.assertEqual(self.target.health, 82)

    def test_extra_attack_thresholds(self):
        for classes, extra in [
            ({"Rogue": 10}, 0),
            ({"Fighter": 4, "Monk": 4}, 0),
            ({"Ranger": 5, "Fighter": 5}, 1),
            ({"Fighter": 11}, 2),
            ({"Fighter": 20}, 3),
        ]:
            with self.subTest(classes=classes):
                self.assertEqual(hero(classes).twoAttacks, extra)

    def test_half_caster_and_combined_slots(self):
        for classes, slots in [
            ({"Ranger": 1}, [2, 0, 0]),
            ({"Paladin": 5}, [4, 2, 0]),
            ({"Paladin": 3, "Wizard": 3}, [4, 3, 2]),
        ]:
            with self.subTest(classes=classes):
                actor = hero(classes)
                self.assertEqual([actor.spellSlots[str(k)] for k in range(1, 4)], slots)
                self.assertEqual(actor.highestSpell, sum(map(bool, slots)))

    def test_smite_pays_once_on_hit(self):
        actor = hero({"Paladin": 5})
        self.natural = 1
        self.strike(actor)
        self.assertEqual(actor.spellSlots["2"], 2)
        self.natural = 15
        self.strike(actor)
        self.strike(actor)
        self.assertEqual(actor.spellSlots["2"], 1)
        self.assertFalse(actor.hasBonusAction)
        self.assertEqual(self.target.health, 80)

    def test_ranger_rider_refreshes_after_turn(self):
        ranger = hero({"Ranger": 5})
        self.strike(ranger)
        self.strike(ranger)
        self.assertEqual(self.target.health, 84)
        combat.begin_turn(ranger, self.grid)
        self.strike(ranger)
        self.assertEqual(self.target.health, 75)

    def test_slot_and_cantrip(self):
        actor = hero({"Wizard": 1})
        actor.spells = {"free": {"lvl": 0}, "costly": {"lvl": 1}}
        combat.spend_spell(actor, "free")
        self.assertEqual(actor.spellSlots["0"], actor.maxSpellSlots["0"])
        combat.spend_spell(actor, "costly")
        self.assertIsNone(combat.spend_spell(actor, "costly"))
        combat.begin_turn(actor, self.grid)
        combat.spend_spell(actor, "costly")
        combat.begin_turn(actor, self.grid)
        self.assertIsNone(combat.spend_spell(actor, "costly"))
        self.assertEqual(actor.spellSlots["1"], 0)

    def test_temporary_hp_and_healing_limit(self):
        self.target.temp_hp = 8
        combat.takeDmg(self.target, self.target, 12, self.grid)
        self.assertEqual((self.target.health, self.target.temp_hp), (96, 0))
        combat.takeHealing(self.target, self.target, 20, self.grid)
        self.assertEqual(self.target.health, 100)

    def test_zone_uses_override_and_expires(self):
        caster = hero({"Wizard": 3})
        zone = create_persistent_spell(
            caster,
            "Storm",
            {
                "save": "Dexterity",
                "dc": 19,
                "dice": ["2d6"],
                "duration": "1 Round",
            },
            [0],
            [(0, 0)],
        )
        caster.concentration_spell = zone
        self.grid.persistent_spells.append(zone)
        combat.begin_turn(self.target, self.grid)
        self.assertEqual(self.target.health, 96)
        tick_persistent_spells(self.grid)
        combat.begin_turn(self.target, self.grid)
        self.assertEqual(self.target.health, 96)
        self.assertIsNone(caster.concentration_spell)

    def test_mixed_hit_defeat_and_resistance(self):
        target = self.target
        target.health = 4
        target.sheet_traits = {"resistances": ["Necrotic"]}
        with patch.object(features, "on_damage") as on_damage:
            dealt = combat.takeDmg(target, target, 2, self.grid, "Cold", extras=[(5, "Necrotic")])
            self.assertEqual(dealt, 4)
            self.assertEqual(
                [call.args[-3:] for call in on_damage.call_args_list],
                [("Cold", 2, False), ("Necrotic", 2, True)],
            )
        combat.takeDmg(target, target, 2, self.grid, "Cold", extras=[(5, "Necrotic")])
        self.assertEqual(target.deathSaves["fail"], [1])

    def test_shield_blocks_until_start_and_costs_one_slot(self):
        victim = self.target = hero({"Wizard": 1})
        self.grid.party, self.grid.enemy = [victim], []
        self.natural = 10
        attacker = hero({"Fighter": 1})
        self.strike(attacker)
        self.strike(attacker)
        self.assertEqual((victim.health, victim.reaction, victim.spellSlots["1"]), (100, 0, 1))
        combat.begin_turn(victim, self.grid)
        self.assertFalse(features.effect(victim, "Shield"))
        victim.spellSlots["1"] = 0
        self.strike(attacker)
        self.assertEqual(victim.health, 93)

    def test_critical_immunity_and_weapon_style(self):
        self.target.sheet_traits = {"immunities": ["Critical Hits"]}
        fighter = hero({"Fighter": 1})
        fighter.sheet_traits = {"feats": ["Great Weapon Fighting"]}
        fighter.weaponList[0].name = "Greatsword"
        self.natural = 20
        self.strike(fighter)
        self.assertEqual(self.target.health, 91)
        fighter.weaponList[0].diceCount = 0
        self.strike(fighter)
        self.assertEqual(self.target.health, 88)

    def test_innate_advantage_dc_and_poison_cancellation(self):
        caster = hero({"Sorcerer": 3})
        features.apply(caster, "Innate Sorcery", caster, 10)
        choice = combat.myAction("Bolt", "Sdmg", 1, 1, None, None, [(0, 0)])
        caster.spells["Bolt"] = dict(
            source="Sorcerer",
            attack="Ranged",
            attack_mod=0,
            dc=16,
            save="",
            lvl=0,
            dice=["1d6"],
            effect="Fire",
            area="",
        )
        dice.set_roll_provider(lambda n, sides, *_: [1, 17][:n] if sides == 20 else [2] * n)
        combat.castSpellTurn(caster, choice, self.grid)
        self.assertEqual(self.target.health, 98)
        features.apply(caster, "Poisoned", self.target, 1)
        combat.castSpellTurn(caster, choice, self.grid)
        self.assertEqual(self.target.health, 98)
        caster.spells["Bolt"].update(attack="", save="Dexterity Save")
        with patch("engine.combat.rollSave", return_value=True) as save:
            combat.castSpellTurn(caster, choice, self.grid)
            self.assertEqual(save.call_args.args[2], 17)

    def duel(self, base, key):
        actor = hero({base: 5})
        actor.strategy = "Balanced"
        actor.sheet_traits = {}
        actor.builds = {key: 5}
        combat.reset_actor(actor)
        self.grid = grid = Map(20, [], [])
        grid.party, grid.enemy = [actor], [self.target]
        grid.repositionActor(actor, (2, 2))
        grid.repositionActor(self.target, (2, 4))
        combat.begin_turn(actor, grid)
        return actor

    def test_colossus_needs_a_wound_and_resets_each_turn(self):
        ranger = self.duel("Ranger", "hunter.marksmanship")
        self.strike(ranger)
        self.assertEqual(self.target.health, 93)
        self.strike(ranger)
        self.strike(ranger)
        self.assertEqual(self.target.health, 77)
        combat.begin_turn(self.target, self.grid)
        self.strike(ranger)
        self.assertEqual(self.target.health, 68)

    def test_mark_cost_and_source_specific_concentration(self):
        ranger = self.duel("Ranger", "hunter.marksmanship")
        choice = next(
            c for c in combat.available_actions(ranger, self.grid)[0] if c.name == "Hunter's Mark"
        )
        choice.targets = [(2, 2)]
        self.assertFalse(combat.doAction(ranger, self.grid, choice))
        self.assertTrue(ranger.hasBonusAction)
        choice.targets = [(2, 4)]
        self.assertTrue(combat.doAction(ranger, self.grid, choice))
        self.assertFalse(combat.doAction(ranger, self.grid, choice))
        self.assertEqual(ranger.resources["Hunter's Mark"], 2)
        features.apply(self.target, choice.name, self.target, 2)
        self.natural = 1
        combat.takeDmg(self.target, ranger, 3, self.grid)
        self.assertIsNone(ranger.concentration_spell)
        self.assertIsNone(features.effect(self.target, choice.name, ranger))
        self.assertTrue(features.effect(self.target, choice.name, self.target))

    def test_swashbuckler_miss_only_protects_from_attacked_enemy(self):
        rogue = self.duel("Rogue", "rogue.outlaw")
        rogue.modDict["Charisma"] = 16
        self.assertEqual(martial.initiative(rogue), rogue.initMod + 3)
        other = hero({"Fighter": 1})
        self.grid.enemy.append(other)
        self.grid.repositionActor(other, (1, 3))
        self.natural = 1
        self.strike(rogue)
        self.assertTrue(self.grid.moveActor(rogue, (2, 8)))
        self.assertEqual((self.target.reaction, other.reaction), (1, 0))
        combat.finish_turn(rogue, self.grid)
        self.assertFalse(rogue.fancy_footwork)

    def test_rakish_audacity_checks_isolation_and_weapon(self):
        rogue = self.duel("Rogue", "rogue.outlaw")
        self.strike(rogue)
        self.assertEqual(self.target.health, 93)
        rogue.weaponList[0].name = "Rapier"
        self.strike(rogue)
        self.strike(rogue)
        self.assertEqual(self.target.health, 73)
        combat.begin_turn(rogue, self.grid)
        other = hero({"Fighter": 1})
        self.grid.enemy.append(other)
        self.grid.repositionActor(other, (1, 3))
        self.strike(rogue)
        self.assertEqual(self.target.health, 66)

    def pair(self, base, key):
        actor = self.duel(base, key)
        companions.attach(self.grid.party)
        pet = actor.companion
        combat.reset_actor(pet)
        self.grid.repositionActor(pet, (1, 3))
        return actor, pet

    def test_command_preserves_attack_budget_and_ownership(self):
        import pickle

        ranger, pet = self.pair("Ranger", "hunter.beast_mastery")
        choices = companions.choices(ranger, self.grid)
        command, replacement = choices
        self.assertTrue(combat.doAction(ranger, self.grid, command))
        self.assertTrue(ranger.hasAction)
        self.assertFalse(ranger.hasBonusAction)
        self.assertFalse(combat.doAction(ranger, self.grid, replacement))
        grid = pickle.loads(pickle.dumps(self.grid))
        self.assertIs(grid.party[0].companion, grid.party[1])
        self.assertIs(grid.party[1].owner, grid.party[0])
        self.assertEqual(companions.choices(grid.party[0], grid), [])
        combat.begin_turn(ranger, self.grid)
        with patch("engine.combat.resolve_strike") as strike:
            self.assertTrue(combat.doAction(ranger, self.grid, replacement))
            self.assertEqual([call.args[0] for call in strike.call_args_list], [pet, ranger])
        combat.takeDmg(self.target, pet, 1000, self.grid)
        self.assertFalse(pet.alive)
        self.assertTrue(ranger.alive)
        self.assertEqual(companions.choices(ranger, self.grid), [])

    def test_familiar_uses_its_reaction_not_an_extra_turn(self):
        owner, imp = self.pair("Warlock", "warlock.demonology")
        (command,) = companions.choices(owner, self.grid)
        imp.reaction_mode = "Never"
        self.assertFalse(combat.doAction(owner, self.grid, command))
        self.assertTrue(owner.hasAction and imp.reaction)
        imp.reaction_mode = "Automatic"
        self.assertTrue(combat.doAction(owner, self.grid, command))
        self.assertFalse(owner.hasAction)
        self.assertFalse(imp.reaction)
        health = self.target.health
        combat.begin_turn(imp, self.grid)
        combat.takeTurn(imp, self.grid)
        self.assertEqual(self.target.health, health)
        self.assertTrue(imp.reaction)

    def test_prepared_trial_keeps_one_pet_and_reports_only_owner(self):
        from model.Simulation.encounterSim import Encounter

        ranger, pet = self.pair("Ranger", "hunter.survival")
        observed = []
        with (
            patch.object(Encounter, "printEncounterStats"),
            patch(
                "model.Simulation.encounterSim.takeTurn",
                side_effect=lambda actor, m, **kw: observed.append(len(m.party)),
            ),
        ):
            trial = Encounter(self.grid.party, [], self.grid.enemy, 2, prepared_map=self.grid, max_rounds=1)
        self.assertEqual(observed, [2] * 6)
        for result in trial.combatStats:
            self.assertEqual(len(result["party_stats"]), 1)
        self.assertIs(pet.owner, ranger)

    def test_enter_then_leave_reach_and_teleport(self):
        walker = self.duel("Rogue", "rogue.outlaw")
        self.grid.repositionActor(self.target, (1, 5))
        self.assertTrue(self.grid.moveActor(walker, (2, 10)))
        self.assertFalse(self.target.reaction)
        self.assertEqual(walker.health, 93)
        self.target.reaction = 1
        self.assertTrue(self.grid.moveActor(walker, (2, 2), movement="forced"))
        self.assertTrue(self.grid.moveActor(walker, (2, 10), movement="teleport"))
        self.assertTrue(self.target.reaction)
        self.assertEqual(walker.health, 93)

    def test_wall_requires_detour_and_movement_cost(self):
        walker = self.duel("Rogue", "rogue.outlaw")
        self.grid.repositionActor(self.target, (8, 8))
        self.grid.walls.add((2, 4))
        self.assertFalse(self.grid.moveActor(walker, (2, 6), budget_hexes=2))
        self.assertEqual(walker._anchor_coord, (2, 2))
        self.assertTrue(self.grid.moveActor(walker, (2, 6), budget_hexes=3))
        self.assertEqual(walker.last_walk[2], 3)

    def test_frenzy_on_intermediate_hex_and_standing(self):
        monk = self.duel("Monk", "monk.brewmaster")
        monk.builds["monk.brewmaster"] = 17
        self.grid.repositionActor(self.target, (1, 5))
        features.apply(monk, "Prone", self.target, 1)
        combat.begin_turn(monk, self.grid)
        self.assertEqual(monk.speed, monk.maxSpeed - 5)
        features.apply(monk, "Patient Defense", monk, 1)
        self.assertTrue(self.grid.moveActor(monk, (2, 10)))
        self.assertEqual(self.target.health, 97)
        self.assertTrue(self.target.reaction)
        self.assertTrue(self.grid.moveActor(monk, (2, 2)))
        self.assertEqual(self.target.health, 97)
