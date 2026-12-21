"""Regression tests for interactive initiative order and duplicate combatants."""
import pickle
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import SimController
from model.Interactive.interactiveEncounter import interactiveEncounter


class Combatant:
    maxHealth = 10
    maxLegRes = maxLegActions = 0
    speed = 30
    alive = True

    def __init__(self, name):
        self.name = name

    def defineSpellSlots(self):
        pass


def make_encounter():
    a, b, c, d = map(Combatant, ('Goblin', 'Hero', 'Ally', 'Goblin'))
    return interactiveEncounter([b, c], [], [a, d], 20, None)


class InitiativeTests(unittest.TestCase):
    def setUp(self):
        self.enc = make_encounter()
        self.order = [self.enc.enemy2List[0], *self.enc.party2List, self.enc.enemy2List[1]]
        self.enc.sortedInitList = dict.fromkeys(self.order, 10)
        self.enc.curTurn = 1
        self.enc.graphicsViewer = Mock(
            character_objs=self.order.copy(), character_items=[Mock() for a in self.order],
            _clean_pixmaps={}, _original_pixmaps={})
        self.enc.map = SimpleNamespace(
            party=self.enc.party2List, enemy=self.enc.enemy2List,
            arrayCenters=dict(enumerate(self.order)), combatLog=Mock(),
            persistent_spells=[SimpleNamespace(rounds_remaining=3)])

    def advance(self, dead, expected, rounds=3):
        for idx in dead:
            self.order[idx].alive = False
            self.enc.removeDeadActors()
        self.enc.nextTurn()
        self.enc.graphicsViewer.setCurTurn.assert_called_once_with(self.order[expected])
        self.assertIs(list(self.enc.sortedInitList)[self.enc.curTurn], self.order[expected])
        self.assertEqual(self.enc.map.persistent_spells[0].rounds_remaining, rounds)

    def test_previous_actor_died(self):
        self.advance([0], 2)

    def test_active_actor_died(self):
        self.advance([1], 2)

    def test_next_actor_died(self):
        self.advance([2], 3)

    def test_active_and_successor_died_in_separate_steps(self):
        self.advance([1, 2], 3)

    def test_last_actor_died_and_round_ticks_once(self):
        self.enc.curTurn = 3
        self.advance([3, 0], 1, rounds=2)
        self.enc.nextTurn()
        self.assertEqual(self.enc.map.persistent_spells[0].rounds_remaining, 2)

    def test_all_die(self):
        for actor in self.order:
            actor.alive = False
        self.enc.nextTurn()
        self.assertFalse(self.enc.sortedInitList)


class IdentityTests(unittest.TestCase):
    def test_legacy_save_and_round_trip(self):
        enc = make_encounter()
        for actor in enc.totalList:
            actor.name = actor.catalog_name
            del actor.catalog_name, actor.actor_id
        enc.interactive_actors = {'Goblin'}
        restored = pickle.loads(pickle.dumps(enc))
        self.assertEqual(restored.interactive_actors, {'Goblin 1', 'Goblin 2'})
        self.assertEqual(len({a.actor_id for a in restored.totalList}), 4)
        restored.interactive_actors = {'Goblin 2'}
        again = pickle.loads(pickle.dumps(restored))
        self.assertEqual(again.interactive_actors, {'Goblin 2'})
        self.assertEqual([(a.name, a.actor_id) for a in restored.totalList],
                         [(a.name, a.actor_id) for a in again.totalList])

    def test_literal_numbered_names_reserved(self):
        actors = list(map(Combatant, ['Goblin', 'Goblin 1', 'Goblin']))
        interactiveEncounter([], [], actors, 20, None)
        self.assertEqual([a.name for a in actors], ['Goblin 2', 'Goblin 1', 'Goblin 3'])

    def test_hp_and_manual_choices_independent(self):
        enc = make_encounter()
        a, b = enc.enemy2List
        a.health = 5
        enc.map = SimpleNamespace(party=enc.party2List, enemy=enc.enemy2List, persistent_spells=[])
        controller = SimController(enc)
        changes = []
        controller.hp_changed.connect(lambda actor, *_: changes.append(actor))
        controller.set_manual_actors({a.name})
        self.assertNotIn(b.name, controller.manual_actors)
        with patch('controller.doAction', side_effect=lambda *_: setattr(b, 'health', 5)):
            controller.take_action(a, None)
        self.assertEqual(changes, [b])


if __name__ == '__main__':
    unittest.main()
