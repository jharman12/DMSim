"""Weapon attack editing in the real combat window and map viewport."""
import unittest
from unittest.mock import patch

if __package__:
    from . import test_session_restore as session
else:
    import test_session_restore as session


class AttackEditing(unittest.TestCase):
    window = session.SessionRestore.window
    save = session.SessionRestore.save
    weapon_turn = session.SessionRestore.weapon_turn
    click_hex = session.SessionRestore.click_hex

    @classmethod
    def setUpClass(cls):
        cls.app = session.QApplication.instance() or session.QApplication([])

    def test_edit_clear_repeat_and_resolve(self):
        w, left, right = self.weapon_turn()
        panel = w.turn_action_panel
        rows = panel.attack_targets
        coords = w.myEncounter.map._coord_list
        self.assertEqual(panel.take_turn_button.text(), 'Resolve attacks')
        self.assertFalse(rows.same.isEnabled())
        self.click_hex(w, left)
        rows.same.click()
        self.assertEqual(w.turnChoice.targets, [coords[left]] * 2)
        self.assertFalse(w.map_view.spellAreaCheck)
        rows.rows[0][0].click()
        self.click_hex(w, right)
        self.assertEqual(w.turnChoice.targets, [coords[right], coords[left]])
        rows.rows[0][1].click()
        self.assertEqual(rows.slots, [None, coords[left]])
        self.assertTrue(w.map_view.spellAreaCheck)
        w.restore_from_save(self.save(w))
        self.assertEqual(rows.slots, [None, coords[left]])
        self.assertEqual(rows.active, 0)
        self.click_hex(w, right)
        self.assertEqual(w.turnChoice.targets, [coords[right], coords[left]])
        rows.clear_all.click()
        self.assertEqual(rows.slots, [None, None])
        self.assertEqual(w.turnChoice.targets, [])
        with patch.object(w.controller, 'take_action') as resolve:
            panel.take_turn_button.click()
            resolve.assert_not_called()
            self.click_hex(w, left)
            with patch.object(session.QMessageBox, 'question', return_value=session.QMessageBox.Yes):
                panel.take_turn_button.click()
            resolve.assert_called_once()
        self.assertEqual(w.turnChoice.targets, [coords[left]] * 2)
        self.assertFalse(rows.isEnabled())
        w.undoTurn()
        self.assertTrue(rows.isEnabled())

    def test_switch_single_weapon_and_dash(self):
        w, left, _ = self.weapon_turn()
        panel = w.turn_action_panel
        w.actor.twoAttacks = 0
        panel.action_dropdown.setCurrentText('dash')
        self.assertTrue(panel.attack_targets.isHidden())
        panel.action_dropdown.setCurrentText('Shortsword')
        self.assertEqual(panel.attack_targets.slots, [None])
        self.assertFalse(panel.attack_targets.isHidden())
        self.click_hex(w, left)
        self.assertEqual(w.turnChoice.targets, [w.myEncounter.map._coord_list[left]])
        self.assertFalse(w.map_view.spellAreaCheck)


if __name__ == '__main__':
    unittest.main()
