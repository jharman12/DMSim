"""High-level campaign rules with deterministic hit and save rolls."""

import unittest
from unittest.mock import patch

from engine import combat, dice, features, hero_classes as hero
from model.map import Map
from model.player import Player
from model.weapon import WeaponNew


def player(key, level=15):
    base = "Paladin" if key.startswith("death_knight") else "Ranger"
    stats = dict.fromkeys(
        ("Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma"), 16
    )
    blade = WeaponNew("Greatsword", "Melee", 5, 3, "d6", 2, 3)
    unit = Player(key, level, 14, 90, stats, {}, [blade], base)
    unit.strategy = "Balanced"
    unit.builds = {key: level}
    unit.sheet_traits = {}
    combat.reset_actor(unit)
    return unit


class HeroClasses(unittest.TestCase):
    def setUp(self):
        self.grid = Map(20, [], [])
        self.a = player("demon_hunter.havoc", 11)
        self.b = player("demon_hunter.vengeance", 11)
        self.grid.enemy.extend([self.a, self.b])
        self.grid.repositionActor(self.a, (4, 6))
        self.grid.repositionActor(self.b, (4, 8))
        dice.set_roll_provider(lambda n, sides, *_: [12 if sides == 20 else 3] * n)
        self.addCleanup(dice.clear_roll_provider)

    def add(self, key, level=15, coord=(4, 4)):
        unit = player(key, level)
        self.grid.party.append(unit)
        self.grid.repositionActor(unit, coord)
        return unit

    def use(self, actor, name):
        choice = next(c for c in features.choices(actor, self.grid) if c.name == name)
        return combat.doAction(actor, self.grid, choice)

    def test_mastery_consumes_one_attack_and_frost_hits_each_creature(self):
        knight = self.add("death_knight.frost")
        ally = self.add("demon_hunter.havoc", 5, (4, 10))
        off_axis = self.add("demon_hunter.havoc", 5, (6, 4))
        with patch("engine.combat.resolve_strike") as attack:
            self.assertTrue(self.use(knight, hero.FROST))
            attack.assert_called_once()
        self.assertEqual([x.health for x in (self.a, self.b, ally, off_axis)], [66, 66, 66, 90])
        self.assertEqual(knight.resources[hero.MASTERY], 0)
        self.assertFalse(knight.hasAction)
        self.assertFalse(list(hero.options(knight, self.grid)))

    def test_blood_intercepts_a_hit_but_not_hp_loss(self):
        knight = self.add("death_knight.blood")
        ally = self.add("hunter.marksmanship", 7, (3, 5))
        before = knight.temp_hp
        combat.resolve_strike(self.a, ally, self.a.weaponList[0], self.grid)
        self.assertEqual((ally.health, knight.health, knight.temp_hp), (90, 75, before))
        self.assertFalse(knight.reaction)
        knight.reaction = 1
        self.assertEqual(hero.on_hit(self.a, ally, self.grid), 0)
        self.assertEqual(knight.resources[hero.MASTERY], 0)

    def test_aspect_any_rune_and_refresh(self):
        knight = self.add("death_knight.unholy", 20)
        self.assertTrue(self.use(knight, hero.ASPECT))
        self.assertEqual(hero.runic_power(knight, self.a, self.grid), "frost")
        knight.health -= 10
        self.assertEqual(hero.runic_power(knight, self.a, self.grid), "blood")
        knight.resources[hero.MASTERY] = 0
        slots = knight.spellSlots.copy()
        self.assertTrue(self.use(knight, hero.FROST))
        self.assertEqual(knight.spellSlots["4"], slots["4"] - 1)
        knight.effects.clear()
        combat.begin_turn(knight, self.grid)
        self.assertTrue(self.use(knight, hero.ASPECT))
        self.assertEqual(knight.spellSlots["5"], slots["5"] - 1)

    def test_fragment_attack_free_of_slots_and_initiative_floor(self):
        hunter = self.add("demon_hunter.devourer")
        hunter.resources["Soul Fragments"] = 0
        hero.ready(hunter, self.grid)
        hero.ready(hunter, self.grid)
        self.assertEqual(hunter.resources["Soul Fragments"], 1)
        slots = hunter.spellSlots.copy()
        hunter._slot_spent = True
        self.assertTrue(self.use(hunter, hero.GLAIVE))
        self.assertEqual(hunter.resources["Soul Fragments"], 0)
        self.assertFalse(hunter.hasBonusAction)
        self.assertTrue(hunter.hasAction)
        self.assertEqual(hunter.spellSlots, slots)
        self.assertEqual([self.a.health, self.b.health], [84, 84])
        hero.ready(self.a, self.grid)
        self.assertEqual(self.a.resources["Soul Fragments"], 3)

    def test_mark_protects_other_targets_and_torment_is_once_per_turn(self):
        hunter = self.add("demon_hunter.havoc")
        features.apply(self.a, "Hunter's Mark", hunter, 10)
        self.assertFalse(hero.disadvantage(self.a, hunter))
        self.assertTrue(hero.disadvantage(self.a, self.b))
        self.assertEqual(hero.torment(hunter, self.a, self.grid), [(3, "Fire")])
        self.assertFalse(hero.torment(hunter, self.a, self.grid))
        combat.begin_turn(self.a, self.grid)
        hunter.sheet_traits["torment"] = "Aura of Pain"
        self.assertFalse(hero.torment(hunter, self.a, self.grid))
        self.assertTrue(features.effect(self.a, "Aura of Pain"))
        self.assertTrue(dice.rollSave(self.a, "Wisdom", 14, self.grid))
        self.assertFalse(features.effect(self.a, "Aura of Pain"))

    def test_level_five_preserves_existing_budget(self):
        knight = self.add("death_knight.frost", 5)
        self.assertFalse(list(hero.options(knight, self.grid)))
        self.assertEqual(knight.resources, {"Rune Strike": 1, "Death Coil": 4, "Runic Power": 2})
