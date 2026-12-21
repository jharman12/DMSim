"""Deterministic checks of form swaps, totem placement, and class actions."""

import pickle
import unittest
from unittest.mock import patch

from engine import combat, dice, features, forms
from engine.size_utils import get_actor_footprint_coords
from model.map import Map
from tests.test_combat_accuracy import hero


class Forms(unittest.TestCase):
    def setUp(self):
        self.actor = hero({"Druid": 6})
        self.actor.modDict["Wisdom"] = 16
        self.enemy = hero({"Fighter": 1})
        self.grid = Map(16, [self.actor], [self.enemy])
        self.center = self.grid._coord_list[len(self.grid._coord_list) // 2]
        self.grid.arrayCenters = dict.fromkeys(self.grid.arrayCenters, "")
        self.grid.repositionActor(self.actor, self.center)
        self.hexes = [self.grid._coord_list[i] for i in self.grid.neighbors(self.center)]
        self.grid.repositionActor(self.enemy, self.hexes[-1])
        dice.set_roll_provider(lambda n, sides, *_: [15 if sides == 20 else 2] * n)
        self.addCleanup(dice.clear_roll_provider)

    def build(self, key, level):
        self.actor.builds = {key: level}
        self.actor.sheet_traits = {}
        features.reset(self.actor)
        combat.begin_turn(self.actor, self.grid)

    def choose(self, name, actor=None):
        return next(c for c in features.choices(actor or self.actor, self.grid) if c.name == name)

    def use(self, name):
        self.assertTrue(combat.doAction(self.actor, self.grid, self.choose(name)))

    def test_cat_and_revert(self):
        self.build("druid.feral", 6)
        a = self.actor
        self.use("Cat Form")
        self.assertEqual((a.ac, a.maxSpeed, a.temp_hp, a.modDict["Strength"]), (16, 40, 18, 16))
        self.assertEqual(a.weaponList[0].diceCount, 2)
        a.advantage = True
        combat.resolve_strike(a, self.enemy, a.weaponList[0], self.grid)
        self.assertEqual(self.enemy.health, 89)
        self.assertTrue(forms.disengaged(a))
        self.assertTrue(features.effect(self.enemy, "Prone"))
        forms.revert(a, self.grid)
        self.assertEqual((a.ac, a.maxSpeed, a.temp_hp, a.modDict["Strength"]), (15, 30, 0, 12))
        self.assertEqual(a.weaponList[0].name, "Blade")

    def druid_spell(self, spec, name, tier):
        self.build("druid." + spec, max(3, tier * 2 - 1))
        self.actor.spells[name] = {"lvl": tier, "source": "Druid"}
        self.actor.spellSlots[str(tier)] = 1

    def test_feral_prowl_free_shape_and_reveal(self):
        self.druid_spell("feral", "Feral Prowl", 2)
        self.actor.resources["Wild Shape"] = 0
        self.use("Feral Prowl")
        self.assertEqual(self.actor.active_form, "Cat Form")
        self.assertTrue(forms.invisible(self.actor))
        self.assertEqual(self.actor.spellSlots["2"], 0)
        combat.resolve_strike(self.actor, self.enemy, self.actor.weaponList[0], self.grid)
        self.assertFalse(forms.invisible(self.actor))

    def test_roar_applies_at_enemy_turn_start(self):
        self.druid_spell("guardian", "Roar of Ursoc", 2)
        self.grid.repositionActor(self.enemy, self.grid._coord_list[1])
        self.use("Roar of Ursoc")
        self.assertEqual(self.actor.active_form, "Bear Form")
        combat.finish_turn(self.actor, self.grid)
        dest = next(c for c in self.hexes if not self.grid.arrayCenters[c])
        self.grid.repositionActor(self.enemy, dest)
        combat.begin_turn(self.enemy, self.grid)
        self.assertTrue(features.effect(self.enemy, "Roared"))
        self.assertFalse(forms.disadvantage(self.enemy, self.actor, self.grid))
        combat.begin_turn(self.actor, self.grid)
        self.assertFalse(features.effect(self.enemy, "Roared"))

    def test_tree_can_cast_and_reverts(self):
        self.druid_spell("restoration", "Tree of Life", 8)
        a = self.actor
        self.grid.repositionActor(self.enemy, self.grid._coord_list[1])
        self.use("Tree of Life")
        self.assertTrue(forms.tree_spell(a, a.spells["Tree of Life"]))
        self.assertEqual((a.ac, a.temp_hp, a.maxSpeed, a.size), (17, 10, 10, "Large"))
        self.assertFalse(getattr(a, "active_form", None))
        a.health -= 15
        combat.takeHealing(a, a, 5, self.grid, spell=True)
        self.assertEqual(a.health, 92)
        features.effect(a, "Tree of Life").remaining = 1
        combat.begin_turn(a, self.grid)
        self.assertEqual((a.ac, a.maxSpeed, a.size), (15, 30, "Medium"))

    def test_innervate_restores_charge_and_grants_slot(self):
        self.druid_spell("restoration", "Innervate", 5)
        self.actor.resources["Wild Shape"] = 0
        self.use("Innervate")
        self.assertEqual(self.actor.resources["Wild Shape"], 1)
        self.assertEqual(self.actor.spellSlots["4"], 1)
        self.assertEqual(self.actor.spellSlots["5"], 0)

    def test_tranquility_resistance_and_bonus_pulse(self):
        self.druid_spell("restoration", "Tranquility", 6)
        a = self.actor
        a.health -= 20
        self.use("Tranquility")
        self.assertTrue(forms.resistant(a, "Slashing", self.grid))
        self.assertFalse(forms.resistant(self.enemy, "Slashing", self.grid))
        self.use("Tranquility Heal")
        self.assertEqual(a.health, 87)
        self.assertFalse(a.hasAction or a.hasBonusAction)

    def test_bear_blocked_then_regenerate(self):
        self.build("druid.guardian", 6)
        a = self.actor
        self.grid.repositionActor(self.enemy, self.grid._coord_list[1])
        choice = self.choose("Bear Form")
        self.grid.walls.update(self.hexes)
        self.assertFalse(combat.doAction(a, self.grid, choice))
        self.assertTrue(a.hasBonusAction)
        self.assertEqual(a.resources["Wild Shape"], 3)
        self.grid.walls.clear()
        self.use("Bear Form")
        self.assertEqual((a.ac, a.twoAttacks, a.weaponList[0].name), (18, 1, "Mangle"))
        self.assertGreater(len(get_actor_footprint_coords(a, self.grid)), 1)
        combat.finish_turn(a, self.grid)
        combat.begin_turn(a, self.grid)
        a.temp_hp = 1
        self.use("Frenzied Regeneration 2")
        self.assertEqual(a.temp_hp, 10)
        self.assertTrue(a._slot_spent)
        forms.revert(a, self.grid)
        self.assertEqual(get_actor_footprint_coords(a, self.grid), [self.center])

    def test_totem_pulse_replacement_and_destruction(self):
        self.build("shaman.restoration", 3)
        a = self.actor
        choice = self.choose("Earthbind Totem")
        choice.targets = [self.center]
        self.assertFalse(combat.doAction(a, self.grid, choice))
        self.use("Earthbind Totem")
        combat.finish_turn(a, self.grid)
        combat.begin_turn(self.enemy, self.grid)
        self.assertEqual(self.enemy.speed, 20)
        restored = pickle.loads(pickle.dumps(self.grid))
        self.assertEqual(restored.party[0].totem.remaining, 9)
        combat.begin_turn(a, self.grid)
        self.use("Wind Rush Totem")
        self.assertEqual(a.totem.name, "Wind Rush Totem")
        combat.finish_turn(a, self.grid)
        self.assertFalse(features.effect(self.enemy, "Earthbind Totem"))
        combat.begin_turn(a, self.grid)
        self.assertEqual(a.speed, 40)
        self.enemy.weaponList[0].range = 30
        attack = self.choose("Attack Totem", self.enemy)
        self.assertTrue(combat.doAction(self.enemy, self.grid, attack))
        self.assertIsNone(a.totem)

    def test_patient_defense_and_frenzy_once(self):
        self.build("monk.brewmaster", 17)
        a = self.actor
        self.use("Patient Defense + Strike")
        self.assertEqual(a.resources["Focus"], 16)
        self.assertTrue(forms.disadvantage(self.enemy, a, self.grid))
        before = self.enemy.health
        forms.movement(a, self.grid)
        self.assertLess(self.enemy.health, before)
        before = self.enemy.health
        forms.movement(a, self.grid)
        self.assertEqual(self.enemy.health, before)

    def test_elemental_combo_consumes_once(self):
        self.build("shaman.elemental", 10)
        self.use("Icefury")
        self.assertEqual(self.enemy.health, 94)
        self.assertTrue(forms.resistant(self.actor, "Fire"))
        with patch("engine.forms.rollSave", return_value=True):
            combat.finish_turn(self.actor, self.grid)
            combat.begin_turn(self.actor, self.grid)
            self.use("Lava Burst")
        self.assertEqual(self.enemy.health, 86)
        self.assertFalse(features.effect(self.enemy, "Fire vulnerability"))
        self.assertEqual(self.actor.resources["Rage"], 3)

    def test_spiritual_protectors_maintain_and_expire(self):
        self.build("shaman.enhancement", 6)
        a, enemy = self.actor, self.enemy
        a.sheet_traits["protector"] = "Distract"
        self.use("Rage")
        combat.resolve_strike(a, enemy, a.weaponList[0], self.grid)
        self.assertFalse(forms.disadvantage(enemy, a, self.grid))
        self.assertTrue(forms.disadvantage(enemy, hero({"Fighter": 1}), self.grid))
        combat.finish_turn(a, self.grid)
        combat.begin_turn(a, self.grid)
        self.assertFalse(features.effect(enemy, "Distract"))
        self.assertTrue(features.effect(a, "Rage"))
        combat.finish_turn(a, self.grid)
        self.assertFalse(features.effect(a, "Rage"))

    def test_stumbling_and_luck(self):
        self.build("monk.brewmaster", 17)
        a = self.actor
        a.sheet_traits["brews"] = ["Stumbling Monk", "Drunkard's Luck"]
        self.use("Flurry of Blows")
        self.assertEqual(a.resources["Focus"], 15)
        self.assertEqual(a.temp_hp, 4)
        self.assertTrue(features.effect(a, "Patient Defense"))
        rolls = iter([[1], [15]])
        dice.set_roll_provider(lambda *_: next(rolls))
        self.assertFalse(dice.rollSave(a, "Dexterity", 12, self.grid))

    def test_redirect_respects_mode_and_blue_lightning(self):
        self.build("monk.brewmaster", 11)
        a, attacker = self.actor, self.enemy
        a.sheet_traits["brews"] = ["Blue Lightning"]
        other = hero({"Fighter": 1})
        self.grid.enemy.append(other)
        self.grid.repositionActor(other, self.hexes[0])
        a.reaction_mode = "Never"
        weapon = attacker.weaponList[0]
        self.assertIsNone(forms.redirect(attacker, a, weapon, self.grid))
        self.assertEqual(a.resources["Focus"], 11)
        a.reaction_mode = "Automatic"
        self.assertIs(forms.redirect(attacker, a, weapon, self.grid), other)
        self.assertLess(attacker.health, 100)
        self.assertEqual(a.reaction, 0)
        self.assertEqual(a.resources["Focus"], 10)
