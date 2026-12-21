"""Small turn choices with known expected values."""
from types import SimpleNamespace as Record
import unittest

from engine import features


def choice(name, kind, value, cost="action"):
    return Record(name=name, type=kind, mod=value, action_type=cost, targets=[(2, 2)], numHit=1)


class Strategy(unittest.TestCase):
    def setUp(self):
        self.grid = Record(arrayCenters={(2, 2): Record(ac=19)})
        self.actor = Record(
            builds={"death_knight.blood": 5},
            spells={},
            strategy="Balanced",
            weaponList=[Record(name="Sword", attackMod=5, attackType="Melee")],
            proficiency=3,
            twoAttacks=True,
            hasBonusAction=True,
            resources={"Rune Strike": 1},
            spellSlots={},
        )

    def test_reserve_bonus_on_likely_hit(self):
        sword = choice("Sword", "Wdmg", 20)
        minor = choice("Minor", "feature", 5, "bonus")
        for order in ([sword, minor], [minor, sword]):
            self.assertIs(features.recommend(self.actor, order, self.grid), sword)

    def test_preferences(self):
        heal = choice("Cure Wounds", "heal", 10)
        self.actor.spells[heal.name] = {"lvl": 1}
        self.actor.role = "Healer"
        self.assertEqual(features.score(self.actor, heal), 15)
        self.actor.strategy = "Conservative"
        self.assertAlmostEqual(features.score(self.actor, heal), 8.25)

    def test_two_paid_spells_do_not_outweigh_single_better_action(self):
        choices = [choice("One", "heal", 9), choice("Two", "heal", 8, "bonus"),
                   choice("Three", "heal", 12)]
        self.actor.spells = {item.name: {"lvl": 1} for item in choices}
        self.assertIs(features.recommend(self.actor, choices, self.grid), choices[2])
