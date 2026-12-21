"""Offscreen campaign round trips using only temporary saves."""
import copy
import json
import os
import pickle
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'App'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PyQt5.QtWidgets import QApplication, QFileDialog, QMessageBox
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QTest
from TestingMap import MapWidget
from controller import SimController
from model.Interactive.interactiveEncounter import interactiveEncounter
from model.monster import createMonsterList
from model.player import createPartyList


class SessionRestore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def window(self, enc=None):
        path = str(ROOT / 'actors' / 'savedObjs') + os.sep
        if enc is None:
            enc = interactiveEncounter(
                createPartyList(['Adrel', 'Aldric'], path=path), [],
                createMonsterList(['Goblin'], path=path), 20,
                str(ROOT / 'App' / 'Maps' / 'TestingMap.webp'))
        w = MapWidget(SimController(enc))
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.controller.set_manual_actors, set())
        w.controller.set_manual_actors(set())
        enc.sortedInitList = dict.fromkeys(enc.party2List + enc.enemy2List, 1)
        return w

    def save(self, w):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'test.dmsave'
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(path), '')), \
                    patch.object(QMessageBox, 'critical', side_effect=AssertionError):
                w.saveEncounter()
            return pickle.loads(path.read_bytes())

    def test_environment_paint_layout_and_save(self):
        w = self.window()
        w.show()
        self.addCleanup(w.close)
        self.app.processEvents()
        w.map_view.fit_map()
        grid = w.myEncounter.map
        i = len(grid._coord_list) // 2
        c = grid._coord_list[i]
        w.light_options['Sunlight'].trigger()
        w.environment_options['flight'].trigger()
        w.environment_options['lair'].trigger()
        w.brush_options['Running water'].trigger()
        self.click_hex(w, i)
        w.brush_options['Shade'].trigger()
        self.click_hex(w, i)
        self.assertIn(c, grid.terrain['Running water'])
        self.assertIn(c, grid.terrain['Shade'])
        w._escape_active_mode()
        layout = json.loads(json.dumps(w._layout_data()))
        w.brush_options['Erase'].trigger()
        self.click_hex(w, i)
        self.assertNotIn(c, grid.terrain['Shade'])
        w._apply_layout(layout)
        self.assertEqual(w._layout_data()['environment'], layout['environment'])
        self.assertTrue(w.light_options['Sunlight'].isChecked())
        self.assertTrue(w.environment_options['lair'].isChecked())
        self.assertFalse(w.environment_options['flight'].isChecked())
        with self.assertRaises(ValueError):
            w._apply_layout(dict(layout, environment={'tiles': {'Climb': [-1]}}))
        w.run_command()
        self.assertFalse(w.environment_menu.isEnabled())
        w.restore_from_save(self.save(w))
        self.assertEqual(w._layout_data()['environment'], layout['environment'])
        self.assertIsNone(w.map_view.terrain_brush)

    def test_empty_map_and_layout(self):
        w = self.window(interactiveEncounter([], [], [], 20, str(ROOT / 'App/Maps/TestingMap.webp')))
        self.assertFalse(w.start_button.isEnabled())
        self.assertFalse(w.simulate_layout_action.isEnabled())
        w.map_view._add_fog_hex(4)
        w._on_walls_changed({7})
        data = self.save(w)
        self.assertFalse(data['encounter_started'])
        dest = self.window(copy.deepcopy(data['encounter']))
        dest.restore_from_save(data)
        self.assertFalse(dest.start_button.isEnabled())
        layout = json.loads(json.dumps(dest._layout_data()))
        full = self.window()
        full._apply_layout(layout)
        self.assertTrue(full.start_button.isEnabled())
        self.assertTrue(full.simulate_layout_action.isEnabled())
        self.assertEqual(full.map_view._fog_indices, {4})
        self.assertEqual(full.map_view._wall_indices, {7})
        self.assertEqual(full.myEncounter.map.arrayCenters[full.myEncounter.map._coord_list[7]], '')

    def test_layout_slots_and_bad_input(self):
        w = self.window()
        layout = json.loads(json.dumps(w._layout_data()))
        layout['slots']['enemy'] = {'Different name': 1}
        layout['slots']['party'] = {'Adrel': 3, 'Aldric': 5}
        w._apply_layout(layout)
        self.assertEqual(w._layout_data()['slots']['enemy'], {'Goblin': 1})
        self.assertEqual(w._layout_data()['slots']['party'], layout['slots']['party'])
        before = w.myEncounter
        with self.assertRaises(ValueError):
            w._apply_layout(dict(layout, fog=[-1]))
        with self.assertRaises(ValueError):
            w._apply_layout(dict(layout, map=['other', 20, 123]))
        self.assertIs(w.myEncounter, before)
        w.run_command()
        self.assertFalse(w.load_layout_action.isEnabled())
        self.assertFalse(w.simulate_layout_action.isEnabled())
        with self.assertRaises(ValueError):
            w._apply_layout(layout)

    def test_map_tools_and_spell_range(self):
        w = self.window()
        w.wall_button.trigger()
        self.assertTrue(w.map_view.wall_mode)
        w.fog_button.trigger()
        self.assertTrue(w.map_view.fog_mode)
        self.assertFalse(w.map_view.wall_mode)
        w.fog_button.trigger()
        grid = w.myEncounter.map
        view = w.map_view
        self.assertEqual(len(grid.arrayCenters), len(view.hex_items))
        for origin in [0, len(grid.arrayCenters) // 2, len(grid.arrayCenters) - 1]:
            with patch.object(view, 'getCurActorHexIndex', return_value=origin):
                view.calcSpellLimit(12)
            self.assertEqual(view.spell_index, [grid._coord_idx[c] for c in grid.arrayCenters
                                                if grid.distanceCalc(origin, grid._coord_idx[c]) <= 12])

    def test_fit_map_and_action_panel(self):
        w = self.window()
        w.resize(1280, 720)
        w.show()
        self.addCleanup(w.close)
        self.app.processEvents()
        view = w.map_view
        for preparing in (True, False):
            self.assertEqual(w._action_dock.isVisible(), not preparing)
            view.fit_map()
            rect = view.mapFromScene(view.map_item.sceneBoundingRect()).boundingRect()
            self.assertTrue(view.viewport().rect().contains(rect))
            if preparing:
                w.run_command()
                self.app.processEvents()
        actor = w.myEncounter.enemy2List[0]
        actor.spells = {"Spark": [9999, {"combat": "y"}]}
        actor._spell_max_uses = {"Spark": 9999}
        w.turn_action_panel.buildSpellSlots(actor)
        self.assertEqual(w.turn_action_panel.spell_slot_layout.count(), 1)

    def test_manual_special_attack_target_save_and_restore(self):
        path = str(ROOT / 'actors' / 'savedObjs') + os.sep
        enc = interactiveEncounter(createPartyList(['Galleus'], path), [],
            createMonsterList(['Death Knight'], path), 20, str(ROOT / 'App/Maps/TestingMap.webp'))
        w = self.window(enc)
        w.show()
        self.addCleanup(w.close)
        enc.sortedInitList = dict.fromkeys(enc.enemy2List + enc.party2List, 1)
        w.controller.set_interactive_actors({'Death Knight', 'Galleus'})
        w.run_command()
        self.app.processEvents()
        w.map_view.fit_map()
        w.turn_action_panel.action_dropdown.setCurrentText('Hellfire Orb')
        self.assertEqual(w.map_view.spellAreaType, 'special')
        grid = enc.map
        idx = next(i for i, c in enumerate(grid._coord_list) if grid.arrayCenters[c] in grid.party)
        self.click_hex(w, idx)
        self.assertEqual(w.turnChoice.castCoord, grid._coord_list[idx])
        data = self.save(w)
        with patch('engine.special.rollSave', return_value=True):
            w.takeTurnButton()
        self.assertIn('Hellfire Orb', w.actor.cooldowns)
        self.assertLess(grid.party[0].health, grid.party[0].maxHealth)
        w.restore_from_save(data)
        self.assertEqual(w.turnChoice.castCoord, grid._coord_list[idx])
        self.assertFalse(w.actor.cooldowns)

    def test_placed_object_and_hazard_round_trip(self):
        from engine import battlefield
        from engine.size_utils import get_actor_anchor_index
        path = str(ROOT / 'actors' / 'savedObjs') + os.sep
        name = 'Professor Putricide, Phase 1'
        enc = interactiveEncounter(createPartyList(['Galleus'], path), [],
              createMonsterList([name], path), 20, str(ROOT / 'App/Maps/TestingMap.webp'))
        w = self.window(enc)
        w.show()
        self.addCleanup(w.close)
        enc.sortedInitList = dict.fromkeys(enc.enemy2List + enc.party2List, 1)
        w.controller.set_interactive_actors({name, 'Galleus'})
        w.run_command()
        self.app.processEvents()
        w.map_view.fit_map()
        grid = enc.map
        origin = get_actor_anchor_index(w.actor, grid)
        cells = [i for i, c in enumerate(grid._coord_list) if not grid.arrayCenters[c]
                 and grid.distanceCalc(origin, i) == 2]
        panel = w.turn_action_panel
        panel.action_dropdown.setCurrentText('Spawn Volatile Ooze')
        self.click_hex(w, cells[0])
        w.takeTurnButton()
        obj, = battlefield.objects(grid)
        self.assertIn(obj, w.map_view.character_objs)
        self.assertNotIn(obj, enc.sortedInitList)
        self.assertEqual(obj._anchor_coord, grid._coord_list[cells[0]])
        panel.bonus_action_dropdown.setCurrentText('Mutated Slime')
        w.bonusSpellButton_pressed()
        self.click_hex(w, cells[-1])
        w.bonusTurnButton()
        self.assertEqual(grid.hazards[0]['center'], grid._coord_list[cells[-1]])
        w.restore_from_save(self.save(w))
        restored = w.myEncounter
        obj, = battlefield.objects(restored.map)
        self.assertIn(obj, w.map_view.character_objs)
        self.assertNotIn(obj, restored.sortedInitList)
        self.assertIs(obj.owner, w.actor)
        self.assertTrue(any('Mutated Slime' in key for key in w.map_view._persistent_zones))
        self.assertFalse(w.actor.hasAction or w.actor.hasBonusAction)

    def test_bonus_target_save_and_restore(self):
        path = str(ROOT / 'actors' / 'savedObjs') + os.sep
        name = 'Prince Keleseth'
        enc = interactiveEncounter(createPartyList(['Galleus'], path), [],
              createMonsterList([name], path), 20, str(ROOT / 'App/Maps/TestingMap.webp'))
        w = self.window(enc)
        w.show()
        self.addCleanup(w.close)
        enc.sortedInitList = dict.fromkeys(enc.enemy2List + enc.party2List, 1)
        w.controller.set_interactive_actors({name, 'Galleus'})
        grid = enc.map
        actor, target = grid.enemy[0], grid.party[0]
        origin = next(c for c in grid._coord_list if grid.arrayCenters[c] is target)
        dest = next(grid._coord_list[i] for i in grid.neighbors(origin) if grid.arrayCenters[grid._coord_list[i]] == '')
        self.assertTrue(grid.moveActor(actor, dest, forced=True, budget_hexes=100))
        w.run_command()
        self.app.processEvents()
        w.map_view.fit_map()
        panel = w.turn_action_panel
        panel.bonus_action_dropdown.setCurrentText('Sanguine Drain')
        main = w.turnChoice
        before = main.castCoord
        w.bonusSpellButton_pressed()
        self.assertEqual(w.map_view.spellAreaType, 'special')
        self.click_hex(w, grid._coord_idx[origin])
        self.assertEqual(w._bonus_choice.castCoord, origin)
        self.assertEqual(main.castCoord, before)
        with patch('engine.special.rollSave', return_value=True):
            w.bonusTurnButton()
        self.assertLess(target.maxHealth, target.undrainedHealth)
        self.assertTrue(w.actor.hasAction)
        self.assertFalse(w.actor.hasBonusAction)
        w.restore_from_save(self.save(w))
        self.assertFalse(w.actor.hasBonusAction)
        self.assertFalse(panel.bonus_take_turn_button.isEnabled())

    def weapon_turn(self):
        path = str(ROOT / 'actors/savedObjs') + os.sep
        enc = interactiveEncounter(
            createPartyList(['Galleus'], path), [], createMonsterList(['Goblin'] * 2, path),
            20, str(ROOT / 'App/Maps/TestingMap.webp'))
        w = self.window(enc)
        w.show()
        self.addCleanup(w.close)
        layout = w._layout_data()
        grid = enc.map
        center = len(grid._coord_list) // 2
        left, right = grid.neighbors(grid._coord_list[center])[:2]
        layout['slots'] = {'party': {'Galleus': center},
                           'enemy': {'Goblin 1': left, 'Goblin 2': right}}
        w._apply_layout(layout)
        w.run_command()
        w.turn_action_panel.action_dropdown.setCurrentText('Shortsword')
        self.app.processEvents()
        w.map_view.fit_map()
        return w, left, right

    def click_hex(self, w, index):
        view = w.map_view
        point = view.mapFromScene(view.arrayCenters[index])
        QTest.mouseMove(view.viewport(), point)
        QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=point)

    def test_repeated_weapon_target_resolves_two_attacks(self):
        w, left, right = self.weapon_turn()
        grid = w.myEncounter.map
        target = grid._coord_list[left]
        self.click_hex(w, left)
        self.assertTrue(w.map_view.spellAreaCheck)
        self.click_hex(w, left)
        self.assertEqual(w.turnChoice.targets, [target, target])
        self.assertFalse(w.map_view.spellAreaCheck)
        self.assertEqual(w.turn_action_panel.targets_label.text().count('Goblin 1'), 2)
        self.click_hex(w, right)
        self.assertEqual(w.turnChoice.targets, [target, target])
        with patch.object(QMessageBox, 'question', side_effect=AssertionError), \
                patch('engine.combat.rollDice', return_value=[12]), \
                patch('engine.combat.takeDmg') as damage:
            w.takeTurnButton()
        self.assertEqual([call.args[1] for call in damage.call_args_list],
                         [grid.arrayCenters[target]] * 2)

    def test_split_weapon_targets_and_reselection(self):
        w, left, right = self.weapon_turn()
        coords = w.myEncounter.map._coord_list
        self.click_hex(w, left)
        self.click_hex(w, right)
        self.assertEqual(w.turnChoice.targets, [coords[left], coords[right]])
        w.turn_action_panel.select_target_button.click()
        self.click_hex(w, right)
        self.assertEqual(w.turnChoice.targets, [coords[right]])

    def test_rapid_second_click_and_resume(self):
        w, left, _ = self.weapon_turn()
        view = w.map_view
        self.click_hex(w, left)
        QTest.mouseDClick(view.viewport(), Qt.LeftButton, pos=view.mapFromScene(view.arrayCenters[left]))
        expected = [w.myEncounter.map._coord_list[left]] * 2
        self.assertEqual(w.turnChoice.targets, expected)
        w.restore_from_save(self.save(w))
        self.assertEqual(w.turnChoice.targets, expected)

    def test_preparation(self):
        w = self.window()
        w.map_view._add_fog_hex(3)
        w._on_walls_changed({5})
        state = self.save(w)
        dest = self.window(copy.deepcopy(state['encounter']))
        dest.restore_from_save(state)
        self.assertTrue(dest.start_button.isEnabled())
        self.assertEqual(dest.map_view._fog_indices, {3})
        self.assertEqual(dest.map_view._wall_indices, {5})
        self.assertIs(dest.map_view.encounter, dest.controller.encounter)
        dest.map_view.loadFromEncounter(dest.map_view.encounter)
        self.assertIs(dest.map_view.curActor, next(iter(dest.myEncounter.sortedInitList)))

    def test_resume_and_legacy(self):
        w = self.window()
        w.run_command()
        w.actor.hasAction = w.actor.hasBonusAction = False
        w.actor.speed, w.actor.reaction = 5, 0
        state = self.save(w)
        legacy = {key: copy.deepcopy(state[key]) for key in
                  ('encounter', 'turn_serial', 'oldest_serial', 'encounter_started')}
        for data in (state, legacy):
            dest = self.window(copy.deepcopy(data['encounter']))
            with patch.object(interactiveEncounter, 'calcTurn', side_effect=AssertionError):
                dest.restore_from_save(data)
            self.assertEqual((dest.actor.speed, dest.actor.reaction), (5, 0))
            self.assertFalse(dest.actor.hasAction)
            self.assertFalse(dest.actor.hasBonusAction)
            self.assertFalse(dest.turn_action_panel.take_turn_button.isEnabled())
            self.assertFalse(dest.turn_action_panel.bonus_take_turn_button.isEnabled())
            self.assertTrue(dest.turn_action_panel.endTurnButton.isEnabled())

    def test_undo_does_not_reenter_turn(self):
        w = self.window()
        w.run_command()
        first = w.actor.name
        w._party_health_on_player = True
        w.player_view_button.trigger()
        player = w._secondary_map_window
        self.addCleanup(player.close)
        w.map_view._add_fog_hex(3)
        w.endTurnButton()
        second = w.actor.name
        self.assertNotEqual(first, second)
        hp = w.actor.health
        w.actor.health -= 1
        w.map_view._remove_fog_hex(3)
        with patch.object(interactiveEncounter, 'calcTurn', side_effect=AssertionError):
            w.undoTurn()
            self.assertEqual((w.actor.name, w.actor.health), (second, hp))
            self.assertEqual(w.map_view._fog_indices, {3})
            self.assertEqual(player._view._fog_indices, {3})
            self.assertIs(player._phw._cards[w.actor.actor_id].actor, w.actor)
            self.assertIs(w.map_view.encounter, w.controller.encounter)
            w.undoTurn()
            self.assertEqual(w.actor.name, first)
            self.assertFalse(w.map_view._fog_indices)
            self.assertFalse(player._view._fog_indices)
        player.close()
        self.assertFalse(w.player_view_button.isChecked())


if __name__ == '__main__':
    unittest.main()
