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
        self.assertEqual(w.turn_action_panel.status.values['Action'].text(), 'Used')
        self.assertEqual([call.args[1] for call in damage.call_args_list],
                         [grid.arrayCenters[target]] * 2)

    def test_totem_point_placement_and_marker(self):
        from App.map_feedback import hover_text
        from engine import features
        from engine.combat import available_actions
        w, left, right = self.weapon_turn()
        actor, panel = w.actor, w.turn_action_panel
        actor.builds = {"shaman.restoration": 3}
        actor.sheet_traits = {}
        features.reset(actor)
        w.turnChoices, w.turnChoice = available_actions(actor, w.myEncounter.map)
        w.turnChoice = copy.copy(w.turnChoice)
        panel.update_turn_panel(actor, w.turnChoices, w.turnChoice)
        panel.pages.setCurrentIndex(1)
        panel.bonus_action_dropdown.setCurrentText("Wind Rush Totem")
        grid = w.myEncounter.map
        empty = next(i for i in grid.neighbors(w.turnChoice.currCoord) if i not in (left,right))
        self.assertIn("Valid target", hover_text(w.map_view, empty))
        w.updateTargets([empty])
        w.bonusTurnButton()
        self.app.processEvents()
        self.assertIn("Wind Rush Totem", hover_text(w.map_view, empty))
        self.assertEqual(actor.totem.coord, grid._coord_list[empty])
        self.assertEqual(grid.arrayCenters[actor.totem.coord], '')

    def test_feature_target_budget_and_undo(self):
        from engine import features
        from engine.combat import available_actions
        w, left, _ = self.weapon_turn()
        actor, panel = w.actor, w.turn_action_panel
        actor.builds = {"death_knight.blood": 5}
        actor.sheet_traits = {}
        actor.modDict["Charisma"] = 16
        features.reset(actor)
        actor.manual_spells = {"Needs adjudication"}
        w.turnChoices, w.turnChoice = available_actions(actor, w.myEncounter.map)
        w.turnChoice = copy.copy(w.turnChoice)
        panel.update_turn_panel(actor, w.turnChoices, w.turnChoice)
        panel.buildSpellSlots(actor)
        self.assertIn("Death Coil 4/4", panel.status.details.text())
        self.assertIn("temp", panel.status.hp.text())
        self.assertIn("Needs adjudication", panel.spell_slot_layout.itemAt(0).widget().text())
        actor.health -= 5
        panel.pages.setCurrentIndex(1)
        panel.bonus_action_dropdown.setCurrentText("Death Coil heal 1d8")
        self.assertEqual(w.map_view.spellRange, 12)
        w.updateTargets([left])
        self.assertFalse(w._bonus_choice.targets)
        w.bonusTurnButton()
        self.assertTrue(actor.hasBonusAction)
        self.assertEqual(actor.resources["Death Coil"], 4)
        w.updateTargets([w.map_view.getCurActorHexIndex()])
        self.assertEqual(panel.bonus_targets_label.text(), actor.name)
        before = actor.health
        w.saveTurnSnapshot()
        w.bonusTurnButton()
        self.assertGreater(actor.health, before)
        self.assertFalse(actor.hasBonusAction)
        self.assertTrue(actor.hasAction)
        self.assertIn("Death Coil 3/4", panel.status.details.text())
        self.assertFalse(panel.bonus_take_turn_button.isEnabled())
        w.undoTurn()
        self.assertEqual(w.actor.health, before)
        self.assertTrue(w.actor.hasBonusAction)
        self.assertIn("Death Coil 4/4", panel.status.details.text())

    def test_bonus_tab_resume_and_resources(self):
        from engine.combat import myAction
        w, left, right = self.weapon_turn()
        panel = w.turn_action_panel
        w.actor.speed = 15
        w.controller.actor_moved.emit(w.actor, left, 15)
        self.assertEqual(panel.status.values['Movement'].text(), '15/30 ft')
        w.actor.health -= 3
        w.controller.hp_changed.emit(w.actor, w.actor.health, w.actor.maxHealth)
        self.assertEqual(panel.status.bar.value(), w.actor.health)
        w.actor.spells['Test spell'] = dict(lvl=1, range='30 ft', area='')
        coord = w.turnChoice.currCoord
        w.turnChoices.append(myAction('Test spell', 'Sdmg', 0, 1, coord, coord, [],
                                      action_type='bonus_action'))
        panel.update_turn_panel(w.actor, w.turnChoices, w.turnChoice)
        panel.action_dropdown.setCurrentText('Shortsword')
        w.updateTargets([left])
        panel.pages.setCurrentIndex(1)
        self.assertTrue(w._targeting_bonus)
        self.assertEqual(w.map_view.spellRange, 6)
        w.updateTargets([right])
        state = self.save(w)
        dest = self.window(state['encounter'])
        dest.restore_from_save(state)
        panel = dest.turn_action_panel
        self.assertEqual(panel.pages.currentIndex(), 1)
        self.assertEqual(panel.bonus_targets_label.text(), 'Goblin 2')
        self.assertEqual(dest._bonus_choice.targets, [dest.myEncounter.map._coord_list[right]])
        with patch.object(dest.controller, 'take_action') as take:
            dest.bonusTurnButton()
            take.assert_called_once()
        self.assertEqual(panel.status.values['Bonus'].text(), 'Used')
        panel.pages.setCurrentIndex(0)
        self.assertTrue(dest.map_view.spellAreaCheck)
        self.assertEqual(panel.attack_targets.assigned, [dest.myEncounter.map._coord_list[left]])

    def test_bonus_spell_cannot_leave_disabled_action_selected(self):
        from engine.combat import myAction
        w, _, _ = self.weapon_turn()
        panel = w.turn_action_panel
        coord = w.turnChoice.currCoord
        for name, kind in [('Blast', 'action'), ('Spark', 'bonus_action')]:
            w.actor.spells[name] = dict(lvl=1, range='30 ft', area='')
            w.turnChoices.append(myAction(name, 'Sdmg', 0, 1, coord, coord, [],
                                          action_type=kind))
        panel.update_turn_panel(w.actor, w.turnChoices, w.turnChoice)
        panel.action_dropdown.setCurrentText('Blast')
        panel.pages.setCurrentIndex(1)
        with patch.object(w.controller, 'take_action'):
            w.bonusTurnButton()
        combo = panel.action_dropdown
        self.assertFalse(combo.model.item(combo.findText('Blast')).isEnabled())
        self.assertNotEqual(combo.currentText(), 'Blast')
        self.assertFalse(w.map_view.spellAreaCheck)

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
            values = dest.turn_action_panel.status.values
            for key in ('Action', 'Bonus', 'Reaction'):
                self.assertEqual(values[key].text(), 'Used')
            self.assertTrue(values['Movement'].text().startswith('5/'))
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
