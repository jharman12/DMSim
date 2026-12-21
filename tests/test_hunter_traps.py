"""Hunter spells exercise actual movement, concentration, and the Attack action."""

import pickle
import unittest

from engine import combat, dice, features, traps
from model.character_builder import quick_build
from model.map import Map
from model.player import Player
from model.weapon import WeaponNew


def adventurer(name, hunter=False):
    stats = dict.fromkeys(
        ("Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma"), 14
    )
    bow = WeaponNew("Longbow", "Ranged", 150, 5, "d8", 1, 3)
    sheet = quick_build("hunter.marksmanship", 17) if hunter else None
    if sheet:
        sheet["known_spells"] = [traps.STING, traps.EXPLODE, traps.FREEZE]
    actor = Player(name, 17, 14, 100, stats, {}, [bow], "Ranger" if hunter else "Fighter", record=sheet)
    combat.reset_actor(actor)
    return actor


class HunterSpells(unittest.TestCase):
    def setUp(self):
        self.hunter, self.enemy = adventurer("Archer", True), adventurer("Ogre")
        self.grid = Map(20, [], [])
        self.grid.party.append(self.hunter)
        self.grid.enemy.append(self.enemy)
        self.grid.repositionActor(self.hunter, (2, 2))
        self.grid.repositionActor(self.enemy, (2, 22))
        self.roll = 4
        dice.set_roll_provider(lambda n, sides, *_: [self.roll if sides == 20 else 2] * n)
        self.addCleanup(dice.clear_roll_provider)
        combat.begin_turn(self.hunter, self.grid)

    def cast(self, name, coord=(2, 16)):
        choices = features.choices(self.hunter, self.grid)
        choice = next(c for c in choices if c.name == name)
        choice.targets = [coord]
        return combat.doAction(self.hunter, self.grid, choice)

    def test_freeze_stops_mid_move_then_damage_releases(self):
        self.assertTrue(self.cast(traps.FREEZE))
        board = pickle.loads(pickle.dumps(self.grid))
        victim = board.enemy[0]
        board.moveActor(victim, (2, 12))
        self.assertEqual(victim._anchor_coord, (2, 18))
        self.assertIsNone(board.party[0].concentration_spell)
        self.assertTrue(features.effect(victim, traps.FREEZE))
        self.assertEqual(victim.speed, 0)
        combat.takeDmg(board.party[0], victim, 1, board)
        self.assertFalse(features.effect(victim, traps.FREEZE))
        self.assertEqual(victim.speed, 30)
        self.assertIsNotNone(self.hunter.concentration_spell)

    def test_trap_does_not_survive_concentration_loss(self):
        self.assertTrue(self.cast(traps.FREEZE))
        combat.takeDmg(self.enemy, self.hunter, 10, self.grid)
        self.assertIsNone(self.hunter.concentration_spell)
        self.assertTrue(self.grid.moveActor(self.enemy, (2, 12)))
        self.assertFalse(features.effect(self.enemy, traps.FREEZE))

    def test_ten_round_timeout_and_failed_placement(self):
        self.grid.walls.add((2, 16))
        self.assertFalse(self.cast(traps.FREEZE))
        self.assertEqual(self.hunter.spellSlots["1"], 4)
        self.assertTrue(self.cast(traps.FREEZE, (2, 14)))
        for _ in range(10):
            combat.begin_turn(self.hunter, self.grid)
        self.assertIsNone(self.hunter.concentration_spell)

    def test_explosion_hits_allies_and_forces_movement_once(self):
        ally = adventurer("Nearby")
        self.grid.party.append(ally)
        self.grid.repositionActor(ally, (2, 12))
        self.assertTrue(self.cast(traps.EXPLODE))
        self.grid.moveActor(self.enemy, (2, 14))
        self.assertEqual(self.enemy.health, 84)
        self.assertEqual(ally.health, 84)
        self.assertEqual(self.hunter.health, 100)
        self.assertEqual(self.enemy._anchor_coord, (2, 26))
        self.assertEqual(ally._anchor_coord, (2, 4))
        self.assertIsNone(self.hunter.concentration_spell)
        self.assertEqual(sum(x is self.enemy for x in self.grid.arrayCenters.values()), 1)

    def test_explosion_save_avoids_damage_and_push(self):
        self.assertTrue(self.cast(traps.EXPLODE))
        self.roll = 20
        self.assertTrue(self.grid.moveActor(self.enemy, (2, 14)))
        self.assertEqual(self.enemy.health, 100)

    def test_sting_pays_on_hit_and_poison_ends_on_save(self):
        self.roll = 12
        self.assertTrue(self.cast(traps.STING, (2, 22)))
        self.assertFalse(self.hunter.hasBonusAction)
        self.assertEqual(self.hunter.spellSlots["3"], 2)
        self.assertTrue(features.effect(self.enemy, "Poisoned"))
        hp = self.enemy.health
        self.roll = 2
        combat.finish_turn(self.enemy, self.grid)
        self.assertEqual(self.enemy.health, hp - 4)
        self.roll = 20
        combat.finish_turn(self.enemy, self.grid)
        self.assertFalse(features.effect(self.enemy, "Poisoned"))
        self.assertFalse(features.effect(self.enemy, traps.STING))

    def test_misses_do_not_consume_sting(self):
        self.roll = 1
        self.assertTrue(self.cast(traps.STING, (2, 22)))
        self.assertTrue(self.hunter.hasBonusAction)
        self.assertFalse(self.hunter.hasAction)
        self.assertEqual(self.hunter.spellSlots["3"], 3)
        self.assertFalse(features.effect(self.enemy, traps.STING))

    def test_controller_reports_actual_stop_and_remaining_speed(self):
        from types import SimpleNamespace
        from controller import SimController

        self.assertTrue(self.cast(traps.FREEZE))
        controller = SimController(SimpleNamespace(map=self.grid))
        events = []
        controller.actor_moved.connect(lambda *args: events.append(args))
        dist, _ = controller.move_actor(self.enemy, (2, 12), self.grid._coord_idx[(2, 12)])
        self.assertEqual(dist, 2)
        self.assertEqual(events, [(self.enemy, self.grid._coord_idx[(2, 18)], 0)])
        combat.takeDmg(self.hunter, self.enemy, 1, self.grid)
        self.assertEqual(self.enemy.speed, 20)
