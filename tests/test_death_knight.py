"""Campaign sheets, runeforging and owner-linked summons."""

import json
import os
from pathlib import Path
import pickle
import tempfile
import unittest
from unittest.mock import patch

from engine import combat, death_knight as dk, dice, features
from engine.persistent import end_concentration
from model.character_builder import EXAMPLES, quick_build, weapon
from model.map import Map
from model.player import createPartyList


class DeathKnight(unittest.TestCase):
    def setUp(self):
        self.grid = Map(20, [], [])
        self.foe = self.load(quick_build("warrior.arms", 17), "Foe")
        self.grid.enemy.append(self.foe)
        self.grid.repositionActor(self.foe, (4, 6))
        dice.set_roll_provider(lambda n, sides, *_: [15 if sides == 20 else 4] * n)
        self.addCleanup(dice.clear_roll_provider)

    def load(self, row, name="Knight"):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "newChars.json").write_text(json.dumps({name: row}))
            return createPartyList([name], folder + os.sep)[0]

    def place(self, row):
        actor = self.load(row)
        self.grid.party.append(actor)
        self.grid.repositionActor(actor, (4, 4))
        combat.begin_turn(actor, self.grid)
        return actor

    def use(self, actor, name):
        choice = next(c for c in features.choices(actor, self.grid) if c.name == name)
        return combat.doAction(actor, self.grid, choice)

    def test_sheet_runes_and_throbis_explicit_preparations(self):
        self.assertEqual(self.load(EXAMPLES["Dedun"]).rune_weapon, "Lance")
        self.assertEqual(self.load(EXAMPLES["Le Stryge"]).rune_weapon, "Greatsword")
        bare = self.load(EXAMPLES["Throbis Warcroft"])
        self.assertIsNone(bare.rune_weapon)
        self.assertIn("Frostscythe", bare.spells)
        self.assertNotIn("Frostscythe", bare.granted_spells)
        self.assertIn("Death Grip", bare.granted_spells)
        self.assertNotIn("Lay on Hands", bare.resources)

    def test_unholy_once_per_turn_including_reactions(self):
        actor = self.place(EXAMPLES["Dedun"])
        actor.strategy = "Conservative"
        lance, other = actor.weaponList[:2]
        args = (actor, self.foe)
        self.assertEqual(dk.on_strike(*args, other, self.grid, False, False), [])
        self.assertEqual(dk.on_strike(*args, lance, self.grid, False, False), [(3, "Necrotic")])
        self.assertFalse(dk.on_strike(*args, lance, self.grid, False, False))
        combat.begin_turn(self.foe, self.grid)
        self.assertEqual(dk.on_strike(*args, lance, self.grid, False, True), [(3, "Necrotic")])

    def test_frost_extra_light_attack_only(self):
        row = quick_build("death_knight.frost", 5)
        row["weapons"] = [weapon("Scimitar", 3, "1d6"), weapon("Shortsword", 3, "1d6")]
        actor = self.place(row)
        actor.strategy = "Conservative"
        self.assertFalse(any(c.name == dk.LIGHT for c in features.choices(actor, self.grid)))
        combat.resolve_strike(actor, self.foe, actor.weaponList[0], self.grid)
        with patch("engine.combat.takeDmg") as hit:
            self.assertTrue(self.use(actor, dk.LIGHT))
            self.assertIn((4, "Cold"), hit.call_args.kwargs["extras"])
        self.assertFalse(actor.hasBonusAction)
        self.assertEqual(actor.resources["Rune Strike"], 1)

    def test_dracthyr_flight_once_and_long_rest(self):
        actor = self.place(EXAMPLES["Le Stryge"])
        self.assertTrue(self.use(actor, dk.FLIGHT))
        self.assertEqual(actor.fly_speed, 30)
        self.assertEqual(actor.resources[dk.FLIGHT], 0)
        features.rest(actor, long=True)
        self.assertEqual(actor.resources[dk.FLIGHT], 1)

    def test_skeletal_spirit_ends_with_concentration(self):
        actor = self.place(quick_build("death_knight.frost", 9))
        self.assertTrue(self.use(actor, dk.SUMMON))
        spirit = actor.undead_spirit
        self.assertIn(spirit, self.grid.party)
        self.assertEqual((spirit.ac, spirit.health, spirit.temp_hp), (14, 20, 0))
        initiative = {actor: 19, self.foe: 4}
        roster = [actor, self.foe]
        dk.sync(self.grid, initiative, roster)
        self.assertEqual(list(initiative), [actor, spirit, self.foe])
        self.assertIn(spirit, roster)
        end_concentration(actor, self.grid)
        combat.removeDeadActors(self.grid, initiative)
        self.assertNotIn(spirit, initiative)
        self.assertNotIn(spirit, self.grid.party)
        self.assertNotIn(spirit, self.grid.arrayCenters.values())

    def test_unholy_summon_extra_damage_concentration_and_duration(self):
        actor = self.place(quick_build("death_knight.unholy", 15))
        actor.strategy = "Aggressive"
        from types import SimpleNamespace

        focus = actor.concentration_spell = SimpleNamespace(spell_name="Bless", effect="")
        self.assertTrue(self.use(actor, dk.UNHOLY))
        spirit = actor.undead_spirit
        self.assertEqual(spirit.temp_hp, 17)
        self.assertEqual(actor.resources["Runic Mastery"], 0)
        self.assertIs(actor.concentration_spell, focus)
        self.assertEqual(spirit.multiAttack["Grave Bolt"], 2)
        restored = pickle.loads(pickle.dumps(self.grid))
        self.assertIs(restored.party[1].owner, restored.party[0])
        with patch("engine.combat.takeDmg") as hit:
            combat.finish_turn(actor, self.grid)
            self.assertEqual([c.kwargs["extras"] for c in hit.call_args_list], [[(8, "Necrotic")], []])
        for _ in range(10):
            dk.begin(actor, self.grid)
        self.assertFalse(spirit.alive)

    def test_opt_in_undead_mount_and_life_bond(self):
        actor = self.place(EXAMPLES["Dedun"])
        dk.attach_steeds(self.grid.party)
        self.assertEqual(len(self.grid.party), 1)
        actor.sheet_traits["steed"] = "Undead"
        dk.attach_steeds(self.grid.party)
        dk.follow(actor, self.grid)
        steed = actor.steed
        self.assertEqual(steed.creature_type, "Undead")
        self.assertEqual(steed.weaponList[0].damage_type, "Necrotic")
        self.assertTrue(features.nearby(actor, steed, self.grid, 5))
        steed.health -= 8
        dk.life_bond(actor, self.grid, 5)
        self.assertEqual(steed.health, steed.maxHealth - 3)

    def test_controlled_mount_initiative_and_ghostly_stride(self):
        from engine import companions, steeds, targeting

        actor = self.place(EXAMPLES["Dedun"])
        actor.sheet_traits["steed"] = "Undead"
        features.reset(actor)
        companions.attach(self.grid.party)
        companions.attach(self.grid.party)
        self.assertEqual(len(self.grid.party), 2)
        order = {actor: 8, actor.steed: 11, self.foe: 4}
        steeds.initiative(order, self.grid)
        self.assertEqual(order[actor], order[actor.steed])
        combat.begin_turn(actor, self.grid)
        self.assertEqual(actor.speed, 60)
        self.assertIsNone(combat.takeTurn(actor.steed, self.grid, interactive=True))
        # Block every crossing in one direction. The mounted route must
        # charge twice for the wall and preserve the obstacle afterwards.
        target = (8, 4)
        self.grid.walls.update(c for c in self.grid._coord_list if c[0] == 6)
        self.assertIn(self.grid._coord_idx[target], targeting.calcMoveHexes(actor, self.grid))
        cost = steeds.cost(actor, self.grid, target)
        self.assertTrue(self.grid.moveActor(actor, target))
        self.assertEqual(actor.last_walk[2], cost)
        self.assertEqual(actor.resources[steeds.STRIDE], 0)
        self.assertTrue(features.nearby(actor, actor.steed, self.grid, 5))
        self.assertTrue(all(self.grid.arrayCenters[c] == "" for c in self.grid.walls))
        combat.finish_turn(actor, self.grid)
        combat.begin_turn(actor, self.grid)
        self.assertFalse(self.grid.moveActor(actor, (4, 4)))
        features.rest(actor, long=True)
        self.assertEqual(actor.resources[steeds.STRIDE], 1)

    def test_mount_in_fresh_trial_and_interactive_rosters(self):
        from model.Interactive.interactiveEncounter import interactiveEncounter
        from model.Simulation.encounterSim import Encounter

        actor = self.load(EXAMPLES["Dedun"])
        actor.sheet_traits["steed"] = True
        enemy = self.load(quick_build("warrior.arms", 3), "Foe")
        with patch.object(Encounter, "printEncounterStats"):
            trial = Encounter([actor], [], [enemy], 1, max_rounds=8)
        self.assertEqual(len(trial.combatStats[0]["party_stats"]), 1)
        self.assertFalse(hasattr(actor, "steed"))
        session = interactiveEncounter([actor], [], [enemy], 20, None)
        session.preCombat(None)
        self.assertEqual(session.sortedInitList[actor], session.sortedInitList[actor.steed])
        saved = pickle.loads(pickle.dumps(session))
        owner, steed = saved.party2List
        self.assertIs(owner.steed, steed)
        self.assertIs(steed.owner, owner)
        self.assertTrue(features.nearby(owner, steed, saved.map, 5))
