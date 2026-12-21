import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from engine import combat
from engine import enfeeblement as e
from engine import features as f
from engine.persistent import end_concentration
from model.character_builder import EXAMPLES, quick_build
from model.map import Map
from model.player import createPartyList


class DedunControl(unittest.TestCase):
    def setUp(self):
        rows = {"Dedun": EXAMPLES["Dedun"], "Enemy": quick_build("warrior.fury", 5)}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "newChars.json").write_text(json.dumps(rows))
            self.a, self.t = createPartyList(list(rows), folder + os.sep)
        self.g = Map(20, [], [])
        self.g.party = [self.a]
        self.g.enemy = [self.t]
        self.g.repositionActor(self.a, (4, 4))
        self.g.repositionActor(self.t, (4, 8))
        combat.begin_turn(self.a, self.g)

    def cast(self, name, failed):
        choices = combat.available_actions(self.a, self.g)[0]
        self.assertNotIn("Command", [c.name for c in choices])
        c = next(c for c in choices if c.name == name and c.type == "feature")
        c.targets = [(4, 8)]
        c.moveCoord = c.currCoord
        tier = "1" if name == e.GROVEL else "2"
        before = self.a.spellSlots[tier]
        with patch("engine.enfeeblement.rollSave", return_value=failed):
            self.assertTrue(combat.doAction(self.a, self.g, c))
        self.assertEqual(before - 1, self.a.spellSlots[tier])
        self.assertFalse(self.a.hasAction)
        combat.finish_turn(self.a, self.g)

    def test_grovel_timing(self):
        self.cast(e.GROVEL, True)
        self.assertFalse(f.effect(self.t, "Prone"))
        self.assertFalse(combat.begin_turn(self.t, self.g))
        self.assertTrue(f.effect(self.t, "Prone"))
        self.assertFalse(self.t.cc)
        combat.finish_turn(self.t, self.g)
        self.assertTrue(combat.begin_turn(self.t, self.g))
        self.assertFalse(f.effect(self.t, "Prone"))
        self.assertEqual(self.t.speed, self.t.maxSpeed // 2)

    def test_saved_grovel(self):
        self.cast(e.GROVEL, False)
        self.assertTrue(combat.begin_turn(self.t, self.g))
        self.assertFalse(f.effect(self.t, "Prone"))

    def test_ray_repeats(self):
        self.cast(e.RAY, True)
        combat.begin_turn(self.t, self.g)
        self.assertTrue(e.strength_attack(self.t, self.t.weaponList[0]))
        with patch("engine.enfeeblement.rollDice", return_value=[6]):
            self.assertEqual(e.penalty(self.t, self.g), 6)
        with patch("engine.enfeeblement.rollSave", return_value=False):
            combat.finish_turn(self.t, self.g)
        self.assertFalse(e.weakened(self.t))
        self.assertIsNone(self.a.concentration_spell)

    def test_saved_ray_once(self):
        self.cast(e.RAY, False)
        self.assertFalse(e.weakened(self.t))
        self.assertTrue(e.next_attack(self.t))
        self.assertFalse(e.next_attack(self.t))

    def test_saved_ray_expires(self):
        self.cast(e.RAY, False)
        combat.begin_turn(self.a, self.g)
        self.assertFalse(e.next_attack(self.t))

    def test_concentration_loss(self):
        self.cast(e.RAY, True)
        end_concentration(self.a, self.g)
        self.assertFalse(e.weakened(self.t))
        self.assertFalse(f.effect(self.t, e.RAY))

    def test_invalid_targets(self):
        self.assertFalse(e.legal(self.a, self.g, e.GROVEL, self.a))
        self.g.walls = [(4, 6)]
        self.assertFalse(e.legal(self.a, self.g, e.RAY, self.t))
