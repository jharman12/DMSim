"""DM map feedback, movement accounting and player privacy checks."""
import os
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'App')]
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.QtWidgets import QApplication
from controller import SimController
from engine.targeting import calcMoveHexes
from map_feedback import hover_text
from model.map import Map
from model.monster import createMonsterList
from model.player import createPartyList
from model.Interactive.interactiveEncounter import interactiveEncounter
from engine.size_utils import get_actor_anchor_index
from TestingMap import MapWidget


class MovementFeedback(unittest.TestCase):
    def setUp(self):
        self.grid = grid = Map(20, [], [])
        self.actor = actor = SimpleNamespace(name='Archer', speed=15)
        grid.arrayCenters[(0, 0)] = actor
        grid.walls = {(0, 2)}
        self.index = grid._coord_idx[(0, 4)]
        self.view = SimpleNamespace(encounter=SimpleNamespace(map=grid), curActor=actor,
                                    _pre_encounter=False, spellAreaCheck=False,
                                    curMoveCoords=calcMoveHexes(actor, grid))

    def test_detour_matches_speed_spent(self):
        text = hover_text(self.view, self.index)
        self.assertIn('10 ft away', text)
        self.assertIn('Move 15 ft', text)
        controller = SimController(self.view.encounter)
        self.actor.speed = 10
        self.assertEqual(controller.move_actor(self.actor, (0, 4), self.index)[0], 0)
        self.assertEqual(self.actor.speed, 10)
        self.actor.speed = 15
        self.assertEqual(controller.move_actor(self.actor, (0, 4), self.index)[0], 3)
        self.assertEqual(self.actor.speed, 0)

    def test_out_of_range_and_valid_target(self):
        self.view.spellAreaCheck = True
        self.view.spellAreaType = 'single'
        self.view.getCurActorHexIndex = lambda: 0
        self.view.spell_index = []
        self.grid.arrayCenters[(0, 4)] = SimpleNamespace(
            name='Wolf 1', health=5, maxHealth=9, active_conditions={'Prone'})
        self.assertIn('Out of range', hover_text(self.view, self.index))
        self.view.spell_index = [self.index]
        text = hover_text(self.view, self.index)
        for detail in ('Valid target', 'Wolf 1', '5/9 HP', 'Prone'):
            self.assertIn(detail, text)


class CombatFeedback(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        path = str(ROOT / 'actors' / 'savedObjs') + os.sep
        enc = interactiveEncounter(
            createPartyList(['Adrel', 'Aldric', 'Galleus', 'Cobo'], path), [],
            createMonsterList(['Goblin'] * 2, path), 20, str(ROOT / 'App/Maps/TestingMap.webp'))
        w = self.window = MapWidget(SimController(enc))
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        self.addCleanup(w.controller.set_manual_actors, set())
        w.controller.set_manual_actors(set())
        enc.sortedInitList = dict.fromkeys(enc.party2List + enc.enemy2List, 1)
        w.resize(1280, 720)
        w.show()
        w.run_command()
        self.app.processEvents()

    def test_laptop_layout_and_live_hp(self):
        w = self.window
        self.assertEqual(w.width(), 1280)
        self.assertLessEqual(w.turn_order_widget.height(), 80)
        cards = w.turn_order_widget.cards
        self.assertEqual([c.full_name for c in cards],
                         [a.name for a in w.myEncounter.sortedInitList])
        self.assertEqual(cards[1].role.text(), 'NEXT')
        for card in w.party_health_widget._cards.values():
            self.assertGreaterEqual(card.height(), card._icon_lbl.height() + 4)
        w.actor.health -= 2
        w.controller.hp_changed.emit(w.actor, w.actor.health, w.actor.maxHealth)
        self.assertEqual(cards[0].hp.text(), f'{w.actor.health}/{w.actor.maxHealth} HP')

    def test_fog_and_private_feedback(self):
        w = self.window
        view = w.map_view
        enemy = w.myEncounter.enemy2List[0]
        idx = get_actor_anchor_index(enemy, w.myEncounter.map)
        enemy.active_conditions.add('Prone')
        view._update_hover(view.mapFromScene(view.arrayCenters[idx]))
        self.assertIn('Prone', view._hover_hint.text())
        self.assertIn('Goblin 1', view._hover_hint.text())
        w._turn_order_on_player = True
        w.player_view_button.trigger()
        player = w._secondary_map_window
        self.addCleanup(player.close)
        view._add_fog_hex(idx)
        view.fog_changed.emit({idx})
        self.app.processEvents()
        public_cards = player._player_turn_order.cards
        self.assertEqual(sum(not c.isHidden() for c in public_cards), 5)
        self.assertTrue(all(not hasattr(c, 'hp') for c in public_cards))
        with patch('TestingMap.paint_tokens') as draw:
            player._view.grab()
            draw.assert_not_called()
            view.grab()
            draw.assert_called()


if __name__ == '__main__':
    unittest.main()
