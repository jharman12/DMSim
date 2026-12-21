"""Actor-owned resources and source-relative timers survive detached sessions."""

import pickle
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engine import features


def build(key, level=5, **changes):
    actor = SimpleNamespace(
        builds={key: level},
        sheet_traits={},
        starting_resources={},
        weaponList=[SimpleNamespace(attackType="Melee", name="Sword")],
        modDict={"Wisdom": 16, "Charisma": 16},
        maxSpellSlots={"1": 4},
        spellSlots={"1": 0},
    )
    vars(actor).update(changes)
    features.reset(actor)
    return actor


class Resources(unittest.TestCase):
    def test_blood_pool_and_recovery(self):
        a = build("death_knight.blood", starting_resources={"Death Coil": 99, "Rune Strike": -1})
        self.assertEqual(a.temp_hp, 8)
        self.assertEqual(a.creature_type, "Undead")
        self.assertEqual(a.resources["Death Coil"], 4)
        self.assertEqual(a.resources["Rune Strike"], 0)
        for amount in (5, 0, -1):
            self.assertFalse(features.spend(a, "Death Coil", amount))
        self.assertTrue(features.spend(a, "Death Coil", 3))
        self.assertTrue(features.spend(a, "Runic Power", 2))
        features.rest(a)
        self.assertEqual(a.resources["Runic Power"], 1)
        self.assertEqual(a.resources["Death Coil"], 1)
        self.assertFalse(features.spend(a, "Rune Strike"))
        a.temp_hp = 0
        features.rest(a, long=True)
        self.assertEqual(a.resources, a.resource_max)
        self.assertEqual(a.temp_hp, 8)
        self.assertEqual(a.spellSlots, {"1": 4})
        self.assertIsNot(a.spellSlots, a.maxSpellSlots)

    def test_resources_scale_by_class_and_recover_at_different_rates(self):
        for level, maximum in [(3, 3), (13, 4), (17, 5)]:
            a = build("demon_hunter.havoc", level)
            self.assertTrue(features.spend(a, "Soul Fragments", maximum))
            features.rest(a)
            self.assertEqual(a.resources["Soul Fragments"], 0)
            features.rest(a, long=True)
            self.assertEqual(a.resources["Soul Fragments"], maximum)
        monk = build("monk.brewmaster")
        self.assertTrue(features.spend(monk, "Focus", 5))
        features.rest(monk)
        self.assertEqual(monk.resources["Focus"], 5)

    def test_independent_sources_refresh_and_expire_after_pickle(self):
        a, b, target = (build("priest.discipline") for _ in range(3))
        grid = SimpleNamespace(party=[a, b], enemy=[target])
        features.apply(target, "Blessing", a, 1)
        features.apply(target, "Blessing", a, 2)
        features.apply(target, "Blessing", b, 1, expiry="start")
        self.assertEqual(len(target.effects), 2)
        copy = pickle.loads(pickle.dumps(grid))
        left, right = copy.party
        (victim,) = copy.enemy
        features.tick(right, copy, "end")
        features.tick(left, copy, "end")
        self.assertEqual(features.effect(victim, "Blessing", left).remaining, 1)
        self.assertEqual(features.effect(victim, "Blessing", right).remaining, 1)
        features.tick(right, copy, "start")
        self.assertIsNone(features.effect(victim, "Blessing", right))
        features.tick(left, copy, "end")
        self.assertFalse(victim.effects)
        self.assertEqual(features.effect(target, "Blessing", a).remaining, 2)
