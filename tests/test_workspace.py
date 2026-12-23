"""Exercise the application shell without touching preferences or campaign data."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5.QtTest import QTest
from PyQt5.QtCore import QSettings, Qt, QEvent
from App import main as ui
from app_paths import initialize_campaign
from engine import dice


class WorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        # Offscreen tests share an application without an outer exec_ loop.
        # Dispose prior editor and map trees before applying app-wide styles.
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.settings = QSettings(str(self.root / "test.ini"), QSettings.IniFormat)
        with patch.object(ui, "QSettings", return_value=self.settings):
            self.w = ui.MainWindow()
        self.b = self.w.encounter_builder
        self.b.enc_store = ui.EncounterStore(self.root / "encounters.json")
        self.b.update_enc_list()
        self.w.resize(1280, 720)
        self.w.show()
        self.app.processEvents()

    def tearDown(self):
        if self.w.map_window:
            self.w.map_window.close()
        dice.clear_roll_provider()
        self.b.set_current_data({})
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()

    def test_keyboard_save_delete_restore_and_layout(self):
        b = self.b
        self.assertIs(self.w.tabs.currentWidget(), b)
        b.name_edit.setText("Trial")
        b.enemy_combo.setFocus()
        b.enemy_combo.setEditText("Goblin")
        QTest.keyClick(b.enemy_combo.lineEdit(), Qt.Key_Return)
        self.assertEqual(b.get_current_data()["enemies"], ["Goblin"])
        QTest.keyClick(b.name_edit, Qt.Key_S, Qt.ControlModifier)
        self.assertIn("Trial", b.enc_store.encounters)
        with patch.object(ui.QMessageBox, "question", return_value=ui.QMessageBox.Yes):
            b.delete_encounter()
        self.assertNotIn("Trial", b.enc_store.encounters)
        b.undo_delete()
        self.assertIn("Trial", b.enc_store.encounters)
        for theme in ("light", "dark"):
            self.w.setTheme(theme)
            self.app.processEvents()
            area = b.findChild(ui.QScrollArea)
            self.assertEqual(area.horizontalScrollBar().maximum(), 0)
            self.assertEqual(area.verticalScrollBar().maximum(), 0)
            self.assertTrue(b.open_btn.isVisible())

    def test_prepared_simulation(self):
        b = self.b
        b.set_current_data(dict(party=["Adrel"], enemies=["Goblin"]))
        with patch.object(ui.QMessageBox, "warning", side_effect=AssertionError):
            b.load_encounter()
            window = self.w.map_window
            before = window._layout_data()
            with patch.object(b, "show_simulation_results") as results:
                window.simulate_layout_action.trigger()
                self.assertTrue(results.call_args.args[0].prepared)
                self.assertEqual(len(results.call_args.args[0].combatStats), 10)
                self.assertEqual(before, window._layout_data())
                b.simulate_encounter()
                self.assertFalse(results.call_args.args[0].prepared)
                self.assertEqual(results.call_count, 2)

    def test_original_saves(self):
        for file in (ui._root / "Encounters").glob("*.dmsave"):
            if file.name not in ("DragonsTest.dmsave", "Helmsdeep.dmsave"):
                continue
            with (self.subTest(file=file.name),
                patch.object(ui.QFileDialog, "getOpenFileName", return_value=(str(file), "")) as select,
                patch.object(ui.QMessageBox, "critical", side_effect=AssertionError)):
                before = file.read_bytes()
                self.b.load_saved_combat()
                select.assert_called_once()
                w = self.w.map_window
                enc = w.myEncounter
                self.assertIs(enc, w.map_view.encounter)
                self.assertEqual(len(w.map_view.hex_items), len(enc.map.arrayCenters))
                self.assertEqual(len(enc.totalList), len({a.actor_id for a in enc.totalList}))
                self.assertEqual(file.read_bytes(), before)
                w.close()

    def test_packaged_data_never_overwrites_existing_files(self):
        bundle = self.root / "bundle"
        dest = self.root / "campaign"
        file = Path("actors/savedObjs/encounters.json")
        (bundle / file).parent.mkdir(parents=True)
        (bundle / file).write_text("{}")
        initialize_campaign(bundle, dest)
        self.assertEqual((dest / file).read_text(), "{}")
        (dest / file).write_text("existing")
        initialize_campaign(bundle, dest)
        self.assertEqual((dest / file).read_text(), "existing")
