from PyQt5.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QTabWidget, QHBoxLayout,
    QPushButton, QMessageBox, QLabel, QApplication, QAction, QActionGroup,
    QListWidget, QDialog, QLineEdit, QSpinBox, QGroupBox, QListWidgetItem,
    QFileDialog, QComboBox, QTextEdit, QInputDialog,
    QScrollArea, QShortcut,
)
from PyQt5.QtCore import Qt, pyqtSignal, QEvent, QSettings, QThread
from PyQt5.QtGui import QPixmap, QKeySequence

import pathlib
import json
import pickle
import sys
import argparse
import shutil
from pathlib import Path

if getattr(sys, 'frozen', False):
    import app_paths as _ap
    _root = _ap.APP_ROOT
else:
    _root = pathlib.Path(__file__).parent.parent
    sys.path.insert(1, str(_root))
    sys.path.insert(2, str(_root / 'App'))

from app_paths import atomic_write, DATA_ROOT as _data_root
from newCharWindow import CharacterEditor, CharacterStore
from monsterWindow import MonsterEditor, MonsterStore
from spellEditor import SpellEditorTab
from TestingMap import MapWidget
from model.player import createPartyList
from model.monster import createMonsterList
from model.Interactive.interactiveEncounter import interactiveEncounter
from model.Simulation.encounterSim import Encounter, SimulationCancelled
from controller import SimController
from engine.difficulty import calculate_difficulty, parse_cr, suggest_quantities
import engine.utils as _engine_utils

_SAVED_OBJS = _data_root / "actors" / "savedObjs"
_DEFAULT_MAP = _data_root / "App" / "Maps" / "TestingMap.webp"


def _resolve_map_image(path: str) -> str:
    """Return *path* if it points to a readable image, otherwise the default map path."""
    if path:
        p = Path(path)
        if not p.is_absolute():
            p = _data_root / p
        if p.exists():
            return str(p)
    return str(_DEFAULT_MAP)


class EncounterStore:
    def __init__(self, file_path=None):
        if file_path is None:
            file_path = _data_root / "actors" / "savedObjs" / "encounters.json"
        self.file_path = Path(file_path)
        self.encounters = {}
        self.load()

    def load(self):
        if self.file_path.exists():
            with open(self.file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.encounters = data
            elif isinstance(data, list):
                self.encounters = {e.get("name", f"encounter_{i}"): e for i, e in enumerate(data)}
        else:
            self.encounters = {}

    def save(self):
        atomic_write(self.file_path, json.dumps(self.encounters, indent=4).encode())

    def add_encounter(self, name, party, npcs, enemies, numHexes, mapImage):
        record = {
            **self.encounters.get(name, {}),
            "name": name,
            "party": party,
            "npcs": npcs,
            "enemies": enemies,
            "numHexes": numHexes,
            "mapImage": mapImage
        }
        self._commit({**self.encounters, name: record})

    def _commit(self, records):
        atomic_write(self.file_path, json.dumps(records, indent=4).encode())
        self.encounters = records

    def delete_encounter(self, name):
        if name in self.encounters:
            self._commit({k: v for k, v in self.encounters.items() if k != name})

    def get_encounter(self, name):
        return self.encounters.get(name)


class TextScale:
    XS = 0
    SM = 1
    MD = 2
    LG = 3
    XL = 4

    BASE = 11  # default font size

    SCALE_MAP = {
        XS: 0.85,
        SM: 0.95,
        MD: 1.00,
        LG: 1.15,
        XL: 1.30,
    }

    
    @classmethod
    def size(cls, scale):
        return int(cls.BASE * cls.SCALE_MAP[scale])


from PyQt5.QtGui import QFont

def set_font(widget, size, weight=QFont.Normal, monospace=False):
    if monospace:
        font = QFont("Consolas")
    else:
        font = widget.font()

    font.setPointSize(size)
    font.setWeight(weight)
    widget.setFont(font)

class SimulationJob(QThread):
    progress = pyqtSignal(int)

    def __init__(self, roster, grid, trials=10):
        super().__init__()
        self.trials = trials
        self.roster = roster
        self.grid = grid
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = Encounter(*self.roster, self.trials, prepared_map=self.grid,
                                    cancelled=self.isInterruptionRequested,
                                    progress_callback=lambda n, total: self.progress.emit(n))
        except SimulationCancelled:
            pass
        except (Exception, SystemExit) as exc:
            self.error = str(exc) or type(exc).__name__


class EncounterBuilderTab(QWidget):
    
    def __init__(self, start_callback, main_window, char_store, mon_store, enc_store):
        super().__init__()

        self.start_callback = start_callback
        self.main_window = main_window
        self.char_store = char_store
        self.mon_store = mon_store
        self.enc_store = enc_store

        self._deleted = None
        self._recent = []
        self._saved_name = None
        self._baseline = None
        outer = QVBoxLayout(self)
        outer.setSpacing(10)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        scroll.setWidget(body)
        outer.addWidget(scroll)
        layout = QVBoxLayout(body)
        layout.setSpacing(12)

        def button(row, text, slot, tip=None):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            if tip:
                btn.setToolTip(tip)
            row.addWidget(btn)
            return btn

        # Saved encounters are independent from the active draft.
        self.library = QDialog(self)
        self.library.setWindowTitle("Saved encounters")
        self.library.resize(520, 440)
        library = QVBoxLayout(self.library)
        self.enc_search = QLineEdit()
        self.enc_search.setPlaceholderText("Find an encounter…")
        self.enc_search.textChanged.connect(self.filter_encounters)
        library.addWidget(self.enc_search)
        self.enc_list = QListWidget()
        self.enc_list.itemDoubleClicked.connect(self._accept_library)
        self.enc_search.returnPressed.connect(self._accept_library)
        self._party_only = False
        library.addWidget(self.enc_list)
        actions = QHBoxLayout()
        library.addLayout(actions)
        button(actions, "Delete", self.delete_encounter).setAutoDefault(False)
        self.undo_delete_btn = button(actions, "Undo delete", self.undo_delete)
        self.undo_delete_btn.hide()
        actions.addStretch()
        button(actions, "Use party", self.use_party)
        button(actions, "Open", self.edit_encounter).setProperty("class", "primary")
        for btn in self.library.findChildren(QPushButton):
            btn.setAutoDefault(False)
        self.update_enc_list()

        tools = QHBoxLayout()
        layout.addLayout(tools)
        button(tools, "New", self.new_encounter)
        button(tools, "Open saved…", self._show_library)
        button(tools, "Duplicate", self.duplicate_encounter)
        self.recent_btn = button(tools, "Recent", self.open_recent)
        self.recent_btn.hide()
        tools.addStretch()
        button(tools, "Resume combat…", self.load_saved_combat)
        title = QHBoxLayout()
        layout.addLayout(title)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("Encounter name")
        self.name_edit.setAccessibleName("Encounter name")
        self.name_edit.setObjectName("draftTitle")
        title.addWidget(self.name_edit, 1)
        self.draft_status = QLabel()
        title.addWidget(self.draft_status)
        button(title, "Save draft", self.save_encounter, "Save the visible draft (Ctrl+S)")

        cards = QHBoxLayout()
        cards.setSpacing(12)
        layout.addLayout(cards, 1)
        self.setup_lists(cards)
        map_group = QGroupBox("Battle map")
        cards.addWidget(map_group, 3)
        maps = QVBoxLayout(map_group)
        self._map_preview = QLabel()
        self._map_preview.setAlignment(Qt.AlignCenter)
        self._map_preview.setMinimumSize(190, 110)
        self._map_preview.setSizePolicy(QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Expanding)
        self._map_preview.setWordWrap(True)
        self._map_preview.installEventFilter(self)
        maps.addWidget(self._map_preview, 1)
        self.map_edit = QLineEdit()
        self.map_edit.setReadOnly(True)
        self.map_edit.setPlaceholderText("Default map")
        self.map_edit.textChanged.connect(self._update_map_preview)
        maps.addWidget(self.map_edit)
        choices = QHBoxLayout()
        maps.addLayout(choices)
        button(choices, "Choose", self.select_saved_map)
        button(choices, "Import", self.import_map_image)
        button(choices, "Reset", self.map_edit.clear)
        grid = QHBoxLayout()
        maps.addLayout(grid)
        grid.addWidget(QLabel("Grid density"))
        self.hex_spin = QSpinBox()
        self.hex_spin.setRange(5, 100)
        self.hex_spin.setValue(20)
        self.hex_spin.setToolTip("Higher values fit more, smaller hexes on the image.")
        grid.addWidget(self.hex_spin)
        self._update_map_preview("")

        footer = QHBoxLayout()
        outer.addLayout(footer)
        self.party_size_label = QLabel()
        self.party_level_label = QLabel()
        self.total_cr_label = QLabel()
        self.difficulty_label = QLabel()
        self.difficulty_label.setObjectName("difficulty")
        for caption, value in (("Allies", self.party_size_label), ("Avg level", self.party_level_label),
                               ("Enemy CR", self.total_cr_label), ("Difficulty", self.difficulty_label)):
            footer.addWidget(QLabel(caption))
            footer.addWidget(value)
            footer.addSpacing(6)
        footer.addStretch()
        footer.addWidget(QLabel("Trials"))
        self.trials_spin = QSpinBox()
        self.trials_spin.setRange(1, 1000)
        self.trials_spin.setValue(10)
        self.trials_spin.setAccessibleName("Simulation trials")
        self.trials_spin.setToolTip("Number of trials for quick estimates and prepared maps")
        footer.addWidget(self.trials_spin)
        self.simulate_btn = button(footer, "Simulate", self.simulate_encounter,
                                   "Quick estimate on a neutral grid")
        self.open_btn = button(footer, "Open map", self.load_encounter, "Prepare positions and fog (F5)")
        self.open_btn.setObjectName("openMap")
        for key, slot in (("Ctrl+S", self.save_encounter), ("F5", self.load_encounter)):
            QShortcut(QKeySequence(key), self, slot, context=Qt.WidgetWithChildrenShortcut)
        self.name_edit.textChanged.connect(self._update_status)
        self.hex_spin.valueChanged.connect(self._update_status)
        self.map_edit.textChanged.connect(self._update_status)
        self.mon_store.catalogChanged.connect(self.refresh_catalog)
        self.set_current_data({})

    def refresh_catalog(self):
        self.avail_chars = self.char_store.get_names()
        self.avail_mons = self.mon_store.get_playable_names()
        for picker, names in ((self.party_combo, self.avail_chars), (self.npc_combo, self.avail_chars),
                              (self.enemy_combo, self.avail_mons)):
            text = picker.currentText()
            picker.clear()
            picker.addItems(names)
            picker.setCurrentIndex(-1)
            picker.setEditText(text)
        self.update_difficulty()

    def character_saved(self, name, add):
        self.refresh_catalog()
        if add:
            self.party_combo.setCurrentText(name)
            self.add_from_combo(self.party_combo, self.party_list)
            self.allies.setCurrentIndex(0)
            self.main_window.tabs.setCurrentWidget(self)

    def _update_status(self):
        dirty = self._baseline != self.get_current_data()
        self.draft_status.setText("Unsaved" if dirty else ("Saved" if self._saved_name else "New draft"))

    def can_discard(self):
        if self._baseline == self.get_current_data():
            return True
        return QMessageBox.question(
            self, "Discard draft?", "Discard unsaved encounter changes?",
            QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel) == QMessageBox.Discard

    def setup_lists(self, layout):
        # Available characters and monsters
        self.avail_chars = self.char_store.get_names()
        self.avail_mons = self.mon_store.get_playable_names()

        # Create group boxes
        party_group = QGroupBox("Party")
        party_layout = QVBoxLayout()
        party_layout.setContentsMargins(10, 10, 10, 10)
        party_layout.setSpacing(8)
        self.party_combo = QComboBox()
        self.party_combo.setEditable(True)
        self.party_combo.addItems(self.avail_chars)
        self.party_combo.setCurrentIndex(-1)  # No selection
        party_layout.addWidget(self.party_combo)
        self.party_list = QListWidget()
        self.party_list.setMinimumHeight(150)
        party_layout.addWidget(self.party_list)
        party_buttons = QHBoxLayout()
        party_buttons.setSpacing(6)
        add_party_btn = QPushButton("Add")
        add_party_btn.setMinimumHeight(30)
        add_party_btn.setToolTip("Add selected character to the party")
        add_party_btn.clicked.connect(lambda: self.add_from_combo(self.party_combo, self.party_list))
        self.party_combo.lineEdit().returnPressed.connect(lambda: self.add_from_combo(self.party_combo, self.party_list))
        remove_party_btn = QPushButton("Remove")
        remove_party_btn.setMinimumHeight(30)
        remove_party_btn.setToolTip("Remove selected character from the party")
        remove_party_btn.clicked.connect(lambda: self.remove_from_list(self.party_list))
        party_buttons.addWidget(add_party_btn)
        party_buttons.addWidget(remove_party_btn)
        party_layout.addLayout(party_buttons)
        party_group.setLayout(party_layout)

        npc_group = QGroupBox("NPCs")
        npc_layout = QVBoxLayout()
        npc_layout.setContentsMargins(10, 10, 10, 10)
        npc_layout.setSpacing(8)
        self.npc_combo = QComboBox()
        self.npc_combo.setEditable(True)
        self.npc_combo.addItems(self.avail_chars)
        self.npc_combo.setCurrentIndex(-1)
        npc_layout.addWidget(self.npc_combo)
        self.npc_list = QListWidget()
        self.npc_list.setMinimumHeight(150)
        npc_layout.addWidget(self.npc_list)
        npc_buttons = QHBoxLayout()
        npc_buttons.setSpacing(6)
        add_npc_btn = QPushButton("Add")
        add_npc_btn.setMinimumHeight(30)
        add_npc_btn.setToolTip("Add selected character as an NPC (allied combatant)")
        add_npc_btn.clicked.connect(lambda: self.add_from_combo(self.npc_combo, self.npc_list))
        self.npc_combo.lineEdit().returnPressed.connect(lambda: self.add_from_combo(self.npc_combo, self.npc_list))
        remove_npc_btn = QPushButton("Remove")
        remove_npc_btn.setMinimumHeight(30)
        remove_npc_btn.setToolTip("Remove selected NPC from the list")
        remove_npc_btn.clicked.connect(lambda: self.remove_from_list(self.npc_list))
        npc_buttons.addWidget(add_npc_btn)
        npc_buttons.addWidget(remove_npc_btn)
        npc_layout.addLayout(npc_buttons)
        npc_group.setLayout(npc_layout)

        enemy_group = QGroupBox("Enemies")
        enemy_layout = QVBoxLayout()
        enemy_layout.setContentsMargins(10, 10, 10, 10)
        enemy_layout.setSpacing(8)
        enemy_combo_layout = QHBoxLayout()
        self.enemy_combo = QComboBox()
        self.enemy_combo.setEditable(True)
        self.enemy_combo.addItems(self.avail_mons)
        self.enemy_combo.setCurrentIndex(-1)
        enemy_combo_layout.addWidget(self.enemy_combo)
        enemy_combo_layout.addWidget(QLabel("Qty:"))
        self.enemy_qty_spin = QSpinBox()
        self.enemy_qty_spin.setRange(1, 100)
        self.enemy_qty_spin.setValue(1)
        self.enemy_qty_spin.setMaximumWidth(60)
        enemy_combo_layout.addWidget(self.enemy_qty_spin)
        enemy_layout.addLayout(enemy_combo_layout)
        self.enemy_list = QListWidget()
        self.enemy_list.setMinimumHeight(150)
        enemy_layout.addWidget(self.enemy_list)
        enemy_buttons = QHBoxLayout()
        enemy_buttons.setSpacing(6)
        add_enemy_btn = QPushButton("Add")
        add_enemy_btn.setMinimumHeight(30)
        add_enemy_btn.setToolTip("Add the selected monster (with quantity) to the enemy list")
        add_enemy_btn.clicked.connect(self.add_multiple_enemies)
        self.enemy_combo.lineEdit().returnPressed.connect(self.add_multiple_enemies)
        remove_enemy_btn = QPushButton("Remove")
        remove_enemy_btn.setMinimumHeight(30)
        remove_enemy_btn.setToolTip("Remove the selected enemy from the list")
        remove_enemy_btn.clicked.connect(lambda: self.remove_from_list(self.enemy_list))
        enemy_buttons.addWidget(add_enemy_btn)
        suggest = QPushButton("Suggest count…")
        suggest.setToolTip("Suggest quantities by difficulty for the chosen or highlighted monster")
        suggest.clicked.connect(self.suggest_enemies)
        enemy_buttons.addWidget(remove_enemy_btn)
        enemy_layout.addLayout(enemy_buttons)
        enemy_layout.addWidget(suggest)
        enemy_group.setLayout(enemy_layout)

        self.allies = QTabWidget()
        self.allies.addTab(party_group, "Party")
        self.allies.addTab(npc_group, "NPCs")
        party_group.setTitle("")
        npc_group.setTitle("")
        layout.addWidget(self.allies, 3)
        layout.addWidget(enemy_group, 4)
        for combo, hint in ((self.party_combo, "Find a character…"), (self.npc_combo, "Find an ally…"),
                            (self.enemy_combo, "Find a monster…")):
            combo.setInsertPolicy(QComboBox.NoInsert)
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
            combo.lineEdit().setPlaceholderText(hint)
            combo.completer().setFilterMode(Qt.MatchContains)
            combo.completer().setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        for delta, text in ((-1, "−1"), (1, "+1")):
            adjust = QPushButton(text)
            adjust.setToolTip("Adjust selected enemy quantity")
            adjust.clicked.connect(lambda checked, d=delta: self.adjust_quantity(d))
            enemy_buttons.insertWidget(1, adjust)
        reuse = QPushButton("Use saved party…")
        reuse.clicked.connect(lambda: self._show_library(True))
        party_layout.addWidget(reuse)

    def eventFilter(self, watched, event):
        if (watched is self._map_preview and event.type() == QEvent.Resize
                and getattr(self, "_valid_map", False)):
            self._scale_preview()
        return super().eventFilter(watched, event)

    def _scale_preview(self):
        self._map_preview.setPixmap(self._preview_source.scaled(
            self._map_preview.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _update_map_preview(self, path: str):
        """Refresh the thumbnail to show the selected map (or the default)."""
        resolved = _resolve_map_image(path)
        selected = Path(path) if path else _DEFAULT_MAP
        px = QPixmap(resolved) if (_data_root / selected).is_file() else QPixmap()
        self._valid_map = not px.isNull()
        if not self._valid_map:
            self._map_preview.setText("Map unavailable · Select or reset")
        else:
            self._preview_source = px
            self._scale_preview()
        # Update placeholder hint
        if path:
            self._map_preview.setToolTip(path)
        else:
            self._map_preview.setToolTip(f"Default map: {_DEFAULT_MAP.name}")

    def import_map_image(self):
        """Pick any image from disk, copy it into App/Maps, and select it."""
        maps_dir = _data_root / "App" / "Maps"
        maps_dir.mkdir(parents=True, exist_ok=True)

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Map Image",
            str(Path.home()),
            "Image Files (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"
        )
        if not file_path:
            return

        src = Path(file_path)
        if src.parent.resolve() == maps_dir.resolve():
            # Already in App/Maps — just select it
            self.map_edit.setText("App\\Maps\\" + src.name)
            return

        destination = maps_dir / src.name
        counter = 1
        while destination.exists():
            destination = maps_dir / f"{src.stem}_{counter}{src.suffix}"
            counter += 1

        try:
            shutil.copy2(src, destination)
            relative_path = "App\\Maps\\" + destination.name
            self.map_edit.setText(relative_path)
            QMessageBox.information(
                self, "Map Imported",
                f"Map saved as: {destination.name}\n\nIt is now available in 'Select Saved Map'."
            )
        except Exception as e:
            QMessageBox.warning(self, "Import Failed", f"Could not copy map image:\n{e}")

    def select_saved_map(self):
        """Pick from maps already saved in App/Maps."""
        maps_dir = _data_root / "App" / "Maps"
        maps_dir.mkdir(parents=True, exist_ok=True)

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Saved Map",
            str(maps_dir),
            "Image Files (*.png *.jpg *.jpeg *.bmp *.gif *.webp)"
        )
        if file_path:
            src = Path(file_path)
            if src.parent.resolve() == maps_dir.resolve():
                self.map_edit.setText("App\\Maps\\" + src.name)
            else:
                # User navigated outside — treat as an import
                QMessageBox.information(
                    self, "Outside Saved Maps",
                    "That file is outside the saved maps folder.\n"
                    "Use 'Import New Map' to copy it in first."
                )

    # ------------------------------------------------------------------
    # Enemy list grouping helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _enemy_display(name: str, count: int) -> str:
        return f"{name} x {count}" if count > 1 else name

    def _set_enemy(self, item, name, count):
        item.setData(Qt.UserRole, (name, count))
        item.setText(self._enemy_display(name, count))

    def adjust_quantity(self, delta):
        item = self.enemy_list.currentItem()
        if item is None:
            return
        name, count = item.data(Qt.UserRole)
        if count + delta > 0:
            self._set_enemy(item, name, count + delta)
        else:
            self.enemy_list.takeItem(self.enemy_list.row(item))
        self.update_difficulty()

    def _read_picker(self, combo):
        text = combo.currentText().strip()
        if not text:
            return None
        index = combo.findText(text, Qt.MatchFixedString)
        if index < 0:
            QMessageBox.warning(self, "Unknown entry", f"Choose an existing entry for {text}.")
            return None
        name = combo.itemText(index)
        combo.setCurrentIndex(-1)
        combo.clearEditText()
        return name

    def add_from_combo(self, combo, list_widget):
        text = self._read_picker(combo)
        if text and not list_widget.findItems(text, Qt.MatchExactly):
            list_widget.addItem(text)
            self.update_difficulty()

    def add_multiple_enemies(self):
        name = self._read_picker(self.enemy_combo)
        if not name:
            return
        quantity = self.enemy_qty_spin.value()
        for i in range(self.enemy_list.count()):
            item = self.enemy_list.item(i)
            existing, count = item.data(Qt.UserRole)
            if name == existing:
                quantity += count
                break
        else:
            item = QListWidgetItem(self.enemy_list)
        self._set_enemy(item, name, quantity)
        self.enemy_list.setCurrentItem(item)
        self.update_difficulty()

    def suggest_enemies(self):
        """Offer explicit total counts without changing the draft until confirmed."""
        data = self.get_current_data()
        allies = data["party"] + data["npcs"]
        row = self.enemy_list.currentItem()
        typed = self.enemy_combo.currentText().strip()
        index = self.enemy_combo.findText(typed, Qt.MatchFixedString)
        name = self.enemy_combo.itemText(index)
        if not typed and row is not None:
            name = row.data(Qt.UserRole)[0]
        if not allies or not name:
            QMessageBox.information(self, "Suggest quantities",
                                    "Add an ally and choose or highlight a monster first.")
            return
        others = [n for n in data["enemies"] if n != name]
        current = len(data["enemies"]) - len(others)
        try:
            if any(not self.char_store.get(n) for n in allies):
                raise ValueError("Resolve missing allies before adjusting the roster.")
            for enemy in set(others + [name]):
                error = self.mon_store.validation_error(enemy)
                if error:
                    raise ValueError(f"{enemy} — {error}")
            level = sum(int(self.char_store.get(n).get("level", 1)) for n in allies) // len(allies)
            crs = [parse_cr(self.mon_store.get(n).get("cr"), None) for n in others + [name]]
            options = suggest_quantities(len(allies), level, crs[:-1], crs[-1], current)
        except (ValueError, TypeError) as exc:
            QMessageBox.warning(self, "Check roster", str(exc))
            return
        labels = [f"{tier}  ·  {name} × {count}" for tier, count in options.items()]
        choice, ok = QInputDialog.getItem(
            self, "Suggest quantities",
            f"Current count: {current}. Choose a new total by estimated difficulty.\n"
            "Other enemies stay fixed. Only reachable tiers with 1–100 copies appear.",
            labels, list(options).index("Medium") if "Medium" in options else 0, False)
        if not ok:
            return
        count = list(options.values())[labels.index(choice)]
        items = (self.enemy_list.item(i) for i in range(self.enemy_list.count()))
        item = next((i for i in items if i.data(Qt.UserRole)[0] == name), None)
        if item is None:
            item = QListWidgetItem(self.enemy_list)
        self._set_enemy(item, name, count)
        self.enemy_list.setCurrentItem(item)
        self.enemy_combo.setCurrentIndex(-1)
        self.enemy_combo.clearEditText()
        self.update_difficulty()

    def remove_from_list(self, list_widget):
        current = list_widget.currentItem()
        if not current:
            return
        if list_widget == self.enemy_list:
            item_name, item_count = current.data(Qt.UserRole)
            if item_count > 1:
                dlg = QDialog(self)
                dlg.setWindowTitle("Remove Enemies")
                dlg.setMinimumWidth(280)
                layout = QVBoxLayout(dlg)
                layout.setSpacing(12)
                layout.setContentsMargins(16, 16, 16, 16)

                name_lbl = QLabel(f"<b>{item_name}</b>")
                name_lbl.setAlignment(Qt.AlignCenter)
                layout.addWidget(name_lbl)

                count_lbl = QLabel(f"Currently on roster: {item_count}")
                count_lbl.setAlignment(Qt.AlignCenter)
                count_lbl.setStyleSheet("color: #aaa;")
                layout.addWidget(count_lbl)

                spin_row = QHBoxLayout()
                spin_row.addWidget(QLabel("Remove:"))
                spin = QSpinBox()
                spin.setRange(1, item_count)
                spin.setValue(1)
                spin.setMinimumWidth(70)
                spin_row.addWidget(spin)
                spin_row.addStretch()
                layout.addLayout(spin_row)

                btn_row = QHBoxLayout()
                btn_row.addStretch()
                cancel_btn = QPushButton("Cancel")
                cancel_btn.clicked.connect(dlg.reject)
                ok_btn = QPushButton("Remove")
                ok_btn.setDefault(True)
                ok_btn.clicked.connect(dlg.accept)
                btn_row.addWidget(cancel_btn)
                btn_row.addWidget(ok_btn)
                layout.addLayout(btn_row)

                if dlg.exec_() != QDialog.Accepted:
                    return
                new_count = item_count - spin.value()
                if new_count <= 0:
                    list_widget.takeItem(list_widget.row(current))
                else:
                    self._set_enemy(current, item_name, new_count)
                self.update_difficulty()
                return
        list_widget.takeItem(list_widget.row(current))
        self.update_difficulty()

    def get_current_data(self):
        party = [self.party_list.item(i).text() for i in range(self.party_list.count())]
        npcs = [self.npc_list.item(i).text() for i in range(self.npc_list.count())]
        # Expand grouped entries: "Orc x 3" -> ["Orc", "Orc", "Orc"]
        enemies = []
        for i in range(self.enemy_list.count()):
            name, count = self.enemy_list.item(i).data(Qt.UserRole)
            enemies.extend([name] * count)
        return {
            "name": self.name_edit.text(),
            "party": party,
            "npcs": npcs,
            "enemies": enemies,
            "numHexes": self.hex_spin.value(),
            "mapImage": self.map_edit.text()
        }

    def set_current_data(self, data):
        self.name_edit.setText(data.get("name", ""))
        self.hex_spin.setValue(data.get("numHexes", 20))
        self.map_edit.setText(data.get("mapImage", ""))
        self.party_list.clear()
        for name in data.get("party", []):
            self.party_list.addItem(name)
        self.npc_list.clear()
        for name in data.get("npcs", []):
            self.npc_list.addItem(name)
        self.enemy_list.clear()
        # Group enemies by name when loading saved data
        from collections import Counter
        counts = Counter(data.get("enemies", []))
        for name, count in counts.items():
            self._set_enemy(QListWidgetItem(self.enemy_list), name, count)
        self.enemy_list.setCurrentRow(0)
        self._saved_name = data.get("name") if data.get("name") in self.enc_store.encounters else None
        self._baseline = self.get_current_data() if self._saved_name or not data else None
        self.update_difficulty()

    def update_enc_list(self):
        self.enc_list.clear()
        filter_text = self.enc_search.text()
        all_names = sorted(self.enc_store.encounters.keys())
        filtered_names = [name for name in all_names if filter_text.lower() in name.lower()]
        for name in filtered_names:
            self.enc_list.addItem(name)
        if filtered_names:
            self.enc_list.setCurrentRow(0)

    def filter_encounters(self):
        self.update_enc_list()

    def set_recent(self, names):
        self._recent = [n for n in names if n in self.enc_store.encounters][:5]
        self.recent_btn.setVisible(bool(self._recent))

    def _remember(self, name):
        self.set_recent([name] + [n for n in self._recent if n != name])

    def open_recent(self):
        menu = QtWidgets.QMenu(self)
        choices = {menu.addAction(name.replace("&", "&&")): name for name in self._recent}
        action = menu.exec_(self.recent_btn.mapToGlobal(self.recent_btn.rect().bottomLeft()))
        if action in choices and self.can_discard():
            name = choices[action]
            self.set_current_data(self.enc_store.get_encounter(name))
            self._remember(name)
        menu.deleteLater()

    def new_encounter(self):
        if self.can_discard():
            self.set_current_data({})
            self.name_edit.setFocus()

    def duplicate_encounter(self):
        self._saved_name = None
        self.name_edit.setText((self.name_edit.text() + " copy").strip())
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def _show_library(self, party_only=False):
        self._party_only = party_only
        self.library.setWindowTitle("Use a saved party" if party_only else "Saved encounters")
        self.enc_search.setFocus()
        self.enc_search.selectAll()
        self.library.exec_()

    def _accept_library(self):
        if self._party_only:
            self.use_party()
        else:
            self.edit_encounter()

    def _selected(self):
        current = self.enc_list.currentItem()
        if not current:
            QMessageBox.warning(self, "Saved encounters", "Select an encounter first.")
            return None
        return self.enc_store.get_encounter(current.text())

    def use_party(self):
        data = self._selected()
        if data is None:
            return
        for name in data.get("party", []):
            if not self.party_list.findItems(name, Qt.MatchExactly):
                self.party_list.addItem(name)
        self.allies.setCurrentIndex(0)
        self.library.accept()
        self.update_difficulty()

    def edit_encounter(self):
        data = self._selected()
        if data is not None and self.can_discard():
            self.set_current_data(data)
            self._remember(self.enc_list.currentItem().text())
            self.library.accept()

    def save_encounter(self):
        data = self.get_current_data()
        name = data["name"].strip()
        if not name:
            self.name_edit.setFocus()
            QMessageBox.warning(self, "Missing name", "Enter a name for the encounter.")
            return
        if name != self._saved_name and name in self.enc_store.encounters:
            if QMessageBox.question(self, "Replace encounter?", f"Replace {name}?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        try:
            self.enc_store.add_encounter(name, data["party"], data["npcs"], data["enemies"],
                                         data["numHexes"], data["mapImage"])
        except OSError as exc:
            QMessageBox.warning(self, "Could not save", str(exc))
            return
        self.name_edit.setText(name)
        self._saved_name = name
        self._baseline = self.get_current_data()
        self._update_status()
        self.enc_search.clear()
        self.update_enc_list()
        self.enc_list.setCurrentItem(self.enc_list.findItems(name, Qt.MatchExactly)[0])
        self._remember(name)
        self.main_window.show_status(f"Saved {name}", 4000)

    def delete_encounter(self):
        data = self._selected()
        if data is None:
            return
        name = self.enc_list.currentItem().text()
        if QMessageBox.question(self, "Delete encounter?", f"Delete {name} from saved encounters?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.enc_store.delete_encounter(name)
        except OSError as exc:
            QMessageBox.warning(self, "Could not delete", str(exc))
            return
        self._deleted = name, data
        self.undo_delete_btn.show()
        self.set_recent(self._recent)
        if name == self._saved_name:
            self._saved_name = self._baseline = None
            self._update_status()
        self.update_enc_list()

    def undo_delete(self):
        if self._deleted is None:
            return
        name, data = self._deleted
        if name in self.enc_store.encounters:
            QMessageBox.warning(self, "Cannot restore", "Another encounter now uses this name.")
            return
        try:
            self.enc_store._commit({**self.enc_store.encounters, name: data})
        except OSError as exc:
            QMessageBox.warning(self, "Could not restore", str(exc))
            return
        self._deleted = None
        self.undo_delete_btn.hide()
        self.enc_search.clear()
        self.update_enc_list()
        self._remember(name)
        self.enc_list.setCurrentItem(self.enc_list.findItems(name, Qt.MatchExactly)[0])

    def _build_roster(self, data, *, preparing=False):
        """Resolve the exact draft once for both play and estimation."""
        if not preparing and (not (data["party"] or data["npcs"]) or not data["enemies"]):
            raise ValueError("Add at least one ally and one enemy before combat.")
        missing = [name for name in data["party"] + data["npcs"]
                   if not self.char_store.get(name)]
        if missing:
            raise ValueError("Unknown characters: " + ", ".join(missing))
        path = str(_SAVED_OBJS) + "\\"
        party = createPartyList(data["party"], path=path)
        npcs = createPartyList(data["npcs"], path=path)
        enemies = createMonsterList(data["enemies"], path=path)
        for key, actors in (("party", party), ("npcs", npcs), ("enemies", enemies)):
            if len(actors) != len(data[key]):
                raise ValueError(f"Some {key} could not be loaded. Check the roster.")
        return party, npcs, enemies

    def load_encounter(self):
        data = self.get_current_data()
        try:
            party, npcs, enemies = self._build_roster(data, preparing=True)
            path = _resolve_map_image(data["mapImage"])
            if not self._valid_map:
                raise ValueError("Map unavailable. Select another image or reset to the default map.")
            encounter = interactiveEncounter(party, npcs, enemies, data["numHexes"], path)
            self.start_callback(SimController(encounter))
        except Exception as exc:
            QMessageBox.warning(self, "Cannot open encounter", str(exc))

    def load_saved_combat(self):
        """Open a .dmsave file and resume the encounter from saved state."""
        filepath, _ = QFileDialog.getOpenFileName(
            self, "Resume Saved Combat", "", "DMSim Save (*.dmsave);;All Files (*)"
        )
        if not filepath:
            return
        try:
            with open(filepath, 'rb') as f:
                save_data = pickle.load(f)
        except Exception as e:
            QMessageBox.critical(self, "Load Failed", f"Could not load save file:\n{e}")
            return

        try:
            import copy
            # MapWidget performs pre-combat placement while it is being created.
            # Keep that work separate from the restored session.
            if save_data.get("save_version", 1) > 2:
                raise ValueError("This save requires a newer version of DMSim.")
            enc = save_data["encounter"]
            # A legacy save may contain the absolute path of another installation.
            image = Path(enc.mapImage or _DEFAULT_MAP)
            if not image.is_file():
                image = _DEFAULT_MAP.parent / image.name
            if not image.is_file() or QPixmap(str(image)).isNull():
                replacement, _ = QFileDialog.getOpenFileName(
                    self, "Locate the saved battle map", str(_DEFAULT_MAP.parent),
                    "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
                if not replacement:
                    return
                image = Path(replacement)
                if QPixmap(str(image)).isNull():
                    raise ValueError("Unable to read the selected battle map.")
            enc.mapImage = str(image)
            controller = SimController(copy.deepcopy(enc))
            self.start_callback(controller, save_data=save_data)
        except Exception as exc:
            QMessageBox.critical(self, "Cannot resume combat", str(exc))

    def update_difficulty(self):
        """Update the encounter difficulty display based on party and enemies using D&D 5e rules."""
        data = self.get_current_data()
        allies = data["party"] + data["npcs"]
        self.party_size_label.setText(str(len(allies)))

        # Average party level
        levels = []
        for name in allies:
            char_data = self.char_store.get(name)
            if char_data:
                try:
                    levels.append(int(char_data.get("level", 1)))
                except (ValueError, TypeError):
                    pass
        avg_level = (sum(levels) // len(levels)) if levels else 1
        self.party_level_label.setText(str(avg_level) if levels else "—")

        # Collect enemy CRs
        enemy_crs = []
        total_cr = 0.0
        for name in data["enemies"]:
            monster_data = self.mon_store.get(name)
            if monster_data:
                cr = parse_cr(monster_data.get("cr", "0"))
                enemy_crs.append(cr)
                total_cr += cr
        self.total_cr_label.setText(f"{total_cr:g}")

        difficulty = calculate_difficulty(len(allies), avg_level, enemy_crs)
        errors = [n for n in set(data["enemies"]) if self.mon_store.validation_error(n)]
        errors += [n for n in allies if not self.char_store.get(n)]
        self.simulate_btn.setEnabled(bool(allies and enemy_crs and not errors))
        self.difficulty_label.setText("Check roster" if errors else difficulty)
        self.difficulty_label.setToolTip(", ".join(sorted(errors)))
        self.allies.setTabText(1, f"NPCs ({self.npc_list.count()})")
        self._update_status()

    def simulate_encounter(self):
        try:
            roster = self._build_roster(self.get_current_data())
        except Exception as exc:
            QMessageBox.warning(self, "Check roster", str(exc))
            return
        self._simulate(self, roster)

    def simulate_prepared(self, window):
        try:
            grid = window._capture_session()["encounter"].map
        except Exception as exc:
            QMessageBox.warning(window, "Could not copy map", str(exc))
            return
        self._simulate(window, (grid.party, [], grid.enemy), grid)

    def _simulate(self, parent, roster, grid=None):
        mode = "Prepared map" if grid is not None else "Quick estimate · Neutral 20-hex grid"
        dialog = QDialog(parent)
        dialog.setWindowTitle("Simulate encounter")
        layout = QVBoxLayout(dialog)
        trials = self.trials_spin.value()
        layout.addWidget(QLabel(f"{mode} · {trials} trials"))
        bar = QtWidgets.QProgressBar()
        bar.setRange(0, trials)
        bar.setValue(0)
        layout.addWidget(bar)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        layout.addWidget(cancel)
        job = SimulationJob(roster, grid, trials)
        job.progress.connect(bar.setValue)
        job.finished.connect(dialog.accept)
        job.start()
        accepted = dialog.exec_() == QDialog.Accepted
        if not accepted:
            job.requestInterruption()
        job.wait()
        dialog.deleteLater()
        if accepted:
            if job.error:
                QMessageBox.warning(parent, "Simulation failed", job.error)
            elif job.result:
                self.show_simulation_results(job.result, parent)

    def _rate_simulation_difficulty(self, stats: list) -> tuple[str, str, str]:
        """
        Rate the encounter difficulty from simulation results.

        Returns (label, color_hex, description).

        Two-stage algorithm:
          Stage 1 — Win rate gates Hard / Deadly / TPK:
            - TPK    : party never wins
            - Deadly : party wins fewer than half the time
            - Hard   : party wins most of the time but deaths occur, or win rate < ~90%

          Stage 2 — For encounters where the party wins consistently with no deaths,
          resource consumption (HP remaining + spell slot pressure) determines
          Trivial / Easy / Medium:
            - Trivial : high HP left AND minimal spell slot use
            - Easy    : moderate HP or moderate slot use
            - Medium  : low HP remaining or heavy slot expenditure
        """
        n = len(stats)
        if n == 0:
            return ("Unknown", "#888888", "No simulation data available.")

        party_wins = sum(1 for s in stats if s['winner'] == 'Party')
        win_rate = party_wins / n
        death_rate = sum(1 for s in stats if s['any_deaths']) / n

        # Avg party HP % averaged across ALL runs (winners + losers)
        hp_remaining = sum(
            sum(p['health_percent'] for p in s['party_stats']) / max(len(s['party_stats']), 1)
            for s in stats
        ) / n

        # Spell pressure: fraction of runs where any caster burned ≥50% of any slot level
        slot_pressure_runs = 0
        for s in stats:
            for p in s['party_stats']:
                used = p.get('spell_slots_used', {})
                remaining = p.get('spell_slots_remaining', {})
                for lvl in used:
                    if lvl == '0':
                        continue
                    total = used.get(lvl, 0) + remaining.get(lvl, 0)
                    if total > 0 and used.get(lvl, 0) / total >= 0.5:
                        slot_pressure_runs += 1
                        break
                else:
                    continue
                break
        slot_pressure = slot_pressure_runs / n

        # ----------------------------------------------------------------
        # Stage 1: win rate / death rate gates the upper difficulty tiers
        # ----------------------------------------------------------------
        if win_rate == 0.0:
            return ("TPK", "#8B0000",
                    "The party lost every completed trial.")

        if win_rate < 0.5 or death_rate > 0:
            return ("Deadly", "#CC2200",
                    "Deadly. The party is likely to have significant losses.")

        # Party wins at least half the time — now check deaths / consistency
        # Hard if: win rate below ~90%, OR deaths occur in a significant number of runs
        if hp_remaining <= 50 or slot_pressure >= 0.60:
            return ("Hard", "#E06000",
                    "Hard. The party can win but expect it be close and have heavy resource expenditure.")

        # ----------------------------------------------------------------
        # Stage 2: Party wins consistently (~always) with negligible deaths.
        # Distinguish Trivial / Easy / Medium purely by resource consumption.
        # ----------------------------------------------------------------
        #   Trivial : HP ≥ 70% remaining AND slot pressure < 25%
        #   Easy    : HP ≥ 50% remaining AND slot pressure < 60%
        #   Medium  : everything else (high slot drain or low HP)
        if hp_remaining >= 85 and slot_pressure < 0.25:
            return ("Trivial", "#2060CC",
                    "Trivial. The party wins without breaking a sweat.")

        if hp_remaining >= 70 and slot_pressure < 0.40:
            return ("Easy", "#4A8F00",
                    "Easy. The party wins comfortably with moderate resource use.")

        return ("Medium", "#B8A000",
                "Medium. The party always wins but spends significant health and spell slots to do so.")

    def show_simulation_results(self, encounter_sim, parent=None):
        """Display simulation results in a dialog window."""
        dialog = QDialog(parent or self)
        dialog.setWindowTitle("Encounter Simulation Results")
        dialog.resize(700, 640)

        layout = QVBoxLayout(dialog)

        # ── Difficulty Banner ────────────────────────────────────────────
        resolved = [stat for stat in encounter_sim.combatStats if stat["winner"] != "Inconclusive"]
        incomplete = len(encounter_sim.combatStats) - len(resolved)
        mode = "Prepared map" if encounter_sim.prepared else "Quick estimate · Neutral 20-hex grid"
        layout.addWidget(QLabel(f"{mode} · {len(resolved)} completed · {incomplete} inconclusive"))
        if not resolved:
            QMessageBox.information(parent or self, "Inconclusive",
                                    f"All trials reached the {encounter_sim.max_rounds} round limit.")
            return
        rating_label, rating_color, rating_desc = self._rate_simulation_difficulty(resolved)
        banner = QLabel(f"Simulation Difficulty:  {rating_label}")
        banner.setAlignment(Qt.AlignCenter)
        banner.setStyleSheet(
            f"background-color: {rating_color}; color: white; "
            f"font-size: 18px; font-weight: bold; padding: 10px; border-radius: 6px;"
        )
        layout.addWidget(banner)

        desc_lbl = QLabel(rating_desc)
        desc_lbl.setAlignment(Qt.AlignCenter)
        desc_lbl.setStyleSheet("font-style: italic; padding: 4px 0 8px 0;")
        layout.addWidget(desc_lbl)

        advice = {
            "TPK": "Try fewer enemies or a weaker lead monster, then rerun the trials.",
            "Deadly": "To reduce losses, remove one enemy or split the fight into waves.",
            "Hard": "For a gentler fight, reduce the largest group or provide cover.",
            "Medium": "Keep this roster for moderate pressure. Check individual death rates below.",
            "Easy": "For more pressure, add one enemy and compare the next trial batch.",
            "Trivial": "For a challenge, try a stronger enemy or a larger group.",
        }
        hint = QLabel(advice.get(rating_label, "") + (
            " Check paths and starting positions for inconclusive trials." if incomplete else
            " Run more trials before relying on a small sample." if len(resolved) < 10 else ""))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # ── Detailed Results ─────────────────────────────────────────────
        results_text = QTextEdit()
        results_text.setReadOnly(True)
        results_text.setStyleSheet("font-family: Consolas, monospace;")
        
        # Build results text
        text = ""
        n_sims = len(resolved)
        party_wins = sum(1 for stat in resolved if stat['winner'] == 'Party')
        enemy_wins = sum(1 for stat in resolved if stat['winner'] == 'Enemy')

        text += "=" * 60 + "\n"
        text += "ENCOUNTER SIMULATION RESULTS\n"
        text += "=" * 60 + "\n\n"

        text += f"DIFFICULTY RATING: {rating_label}\n"
        text += f"  {rating_desc}\n\n"
        if getattr(encounter_sim,'coverage',None):
            text += "Simulation assumptions\n"
            for name,notes in encounter_sim.coverage.items():
                text += f"  {name} — {notes}\n"
            text += "\n"

        # Win rate
        text += "Win Rate:\n"
        text += f"  Party Wins: {party_wins}/{n_sims} ({party_wins/n_sims*100:.1f}%)\n"
        text += f"  Enemy Wins: {enemy_wins}/{n_sims} ({enemy_wins/n_sims*100:.1f}%)\n\n"

        # Combat length
        avg_turns = sum(stat['turns'] for stat in resolved) / n_sims
        min_turns = min(stat['turns'] for stat in resolved)
        max_turns = max(stat['turns'] for stat in resolved)
        text += "Combat Duration:\n"
        text += f"  Average Rounds: {avg_turns:.1f}\n"
        text += f"  Min Rounds: {min_turns}\n"
        text += f"  Max Rounds: {max_turns}\n\n"

        # Death statistics
        combats_with_deaths = sum(1 for stat in resolved if stat['any_deaths'])
        text += "Party Deaths:\n"
        text += f"  Combats with deaths: {combats_with_deaths}/{n_sims} ({combats_with_deaths/n_sims*100:.1f}%)\n\n"
        
        # Per-character statistics
        if resolved and resolved[0]['party_stats']:
            text += "Per-Character Statistics:\n"
            text += "-" * 60 + "\n"
            
            # Get unique character names
            char_names = list(set(s['name'] for combat in resolved for s in combat['party_stats']))
            
            for char_name in sorted(char_names):
                char_stats = []
                for combat in resolved:
                    char_stat = next((s for s in combat['party_stats'] if s['name'] == char_name), None)
                    if char_stat:
                        char_stats.append(char_stat)
                
                if not char_stats:
                    continue
                
                deaths = sum(1 for s in char_stats if not s['is_alive'])
                avg_health_percent = sum(s['health_percent'] for s in char_stats) / len(char_stats)
                avg_final_health = sum(s['final_health'] for s in char_stats) / len(char_stats)
                max_health = char_stats[0]['max_health']
                
                text += f"\n{char_name}:\n"
                text += f"  Death Rate: {deaths}/{n_sims} ({deaths/n_sims*100:.1f}%)\n"
                text += f"  Avg Final Health: {avg_final_health:.1f}/{max_health} ({avg_health_percent:.1f}%)\n"
                
                # Spell slot usage
                if char_stats[0]['spell_slots_used']:
                    text += f"  Avg Spell Slots Used:\n"
                    for level in sorted(char_stats[0]['spell_slots_used'].keys()):
                        if level == '0':
                            continue
                        total_used = sum(s['spell_slots_used'].get(level, 0) for s in char_stats)
                        avg_used = total_used / len(char_stats)
                        max_slots = char_stats[0]['spell_slots_used'].get(level, 0) + char_stats[0]['spell_slots_remaining'].get(level, 0)
                        if max_slots > 0:
                            text += f"    Level {level}: {avg_used:.1f}/{max_slots}\n"
        
        text += "\n" + "=" * 60 + "\n"
        
        results_text.setPlainText(text)
        layout.addWidget(results_text)
        
        # Add close button
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(dialog.accept)
        layout.addWidget(close_btn)
        
        dialog.exec_()
    
    def applyFonts(self):
        mw = self.window()
        if mw is None:
            return

        base = mw.TextScale.size(mw.text_scale)
        # Apply to buttons, etc.
        for widget in self.findChildren(QPushButton):
            set_font(widget, base)

from PyQt5 import QtCore, QtGui, QtWidgets


class AppThemes:
    LIGHT = """
    /* ── Base ── */
    QWidget {
        background-color: #f0f2f5;
        color: #1a1a2e;
        font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    }
    QMainWindow, QDialog {
        background-color: #f0f2f5;
    }

    /* ── GroupBox ── */
    QGroupBox {
        background-color: #e8ecf2;
        border: 1px solid #c0c8d8;
        border-radius: 6px;
        margin-top: 10px;
        padding-top: 6px;
        font-weight: bold;
    }
    QGroupBox::title {
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 10px;
        padding: 2px 6px;
        color: #1a4a8a;
        background-color: #f0f2f5;
        border-radius: 3px;
    }

    /* ── Labels ── */
    QLabel {
        background-color: transparent;
        color: #1a1a2e;
    }

    /* ── Inputs ── */
    QLineEdit, QTextEdit, QPlainTextEdit {
        background-color: #ffffff;
        border: 1px solid #b0bcd0;
        border-radius: 4px;
        padding: 4px 6px;
        color: #1a1a2e;
        selection-background-color: #a8c8f0;
    }
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
        border: 1px solid #1a6bb0;
        background-color: #fafdff;
    }
    QLineEdit:read-only { background-color: #ebebeb; color: #666; }

    QComboBox {
        background-color: #ffffff;
        border: 1px solid #b0bcd0;
        border-radius: 4px;
        padding: 4px 6px;
        color: #1a1a2e;
        min-height: 24px;
    }
    QComboBox:focus { border: 1px solid #1a6bb0; }
    QComboBox::drop-down { border: none; width: 20px; }
    QComboBox::down-arrow { image: none; width: 0; height: 0;
        border-left: 4px solid transparent; border-right: 4px solid transparent;
        border-top: 5px solid #666; margin-right: 4px; }
    QComboBox QAbstractItemView {
        background-color: #ffffff; border: 1px solid #b0bcd0;
        selection-background-color: #d0e8f8; color: #1a1a2e;
    }

    QSpinBox, QDoubleSpinBox {
        background-color: #ffffff;
        border: 1px solid #b0bcd0;
        border-radius: 4px;
        padding: 3px 6px;
        color: #1a1a2e;
    }
    QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #1a6bb0; }

    /* ── Buttons ── */
    QPushButton {
        background-color: #e0e8f4;
        border: 1px solid #a0b8d8;
        border-radius: 4px;
        padding: 5px 12px;
        color: #1a1a2e;
        font-weight: 500;
        min-height: 26px;
    }
    QPushButton:hover { background-color: #cddaf0; border-color: #7899c8; }
    QPushButton:pressed { background-color: #b8cbea; }
    QPushButton:checked { background-color: #c8f0c8; color: #1a5a1a; border: 2px solid #4caf50; }
    QPushButton:disabled { background-color: #d8d8d8; color: #999; border-color: #ccc; }
    QPushButton[class="primary"] {
        background-color: #1a6bb0; color: #ffffff;
        border: 1px solid #1254a0; border-radius: 4px;
        padding: 6px 16px; font-weight: bold;
    }
    QPushButton[class="primary"]:hover { background-color: #2577be; border-color: #0e4a8e; }
    QPushButton[class="primary"]:pressed { background-color: #0f5090; }
    QPushButton[class="primary"]:disabled { background-color: #a0b8cc; color: #ddd; }

    QToolButton {
        background-color: #e0e8f4; border: 1px solid #a0b8d8;
        border-radius: 4px; padding: 5px 8px; color: #1a1a2e;
    }
    QToolButton:hover { background-color: #cddaf0; border-color: #7899c8; }
    QToolButton:pressed { background-color: #b8cbea; }
    QToolButton:checked { background-color: #c8f0c8; color: #1a5a1a; border: 2px solid #4caf50; }

    /* ── Progress ── */
    QProgressBar {
        border: 1px solid #b0bcd0; border-radius: 4px;
        background: #dde4ee; text-align: center; color: #333;
    }
    QProgressBar::chunk { background: #4caf50; border-radius: 3px; }

    /* ── Lists & Tables ── */
    QListWidget, QTreeWidget, QTableWidget {
        background-color: #ffffff; border: 1px solid #c0c8d8;
        border-radius: 4px; outline: none;
    }
    QListWidget::item { padding: 3px 6px; border-radius: 3px; }
    QListWidget::item:hover { background-color: #e0eaf6; }
    QListWidget::item:selected { background-color: #b8d4f0; color: #1a1a2e; }

    /* ── Scroll bars ── */
    QScrollBar:vertical { background: #e8ecf2; width: 10px; border-radius: 5px; margin: 0; }
    QScrollBar::handle:vertical { background: #b0bcd0; min-height: 20px; border-radius: 5px; }
    QScrollBar::handle:vertical:hover { background: #8899b8; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
    QScrollBar:horizontal { background: #e8ecf2; height: 10px; border-radius: 5px; margin: 0; }
    QScrollBar::handle:horizontal { background: #b0bcd0; min-width: 20px; border-radius: 5px; }
    QScrollBar::handle:horizontal:hover { background: #8899b8; }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }

    /* ── Splitter ── */
    QSplitter::handle { background: #c0c8d8; }
    QSplitter::handle:hover { background: #1a6bb0; }
    QSplitter::handle:horizontal { width: 4px; }
    QSplitter::handle:vertical { height: 4px; }

    /* ── Menu bar ── */
    QMenuBar { background-color: #e4eaf4; color: #1a1a2e; border-bottom: 1px solid #c0c8d8; padding: 2px; }
    QMenuBar::item { padding: 4px 10px; border-radius: 4px; }
    QMenuBar::item:selected { background-color: #d0dcea; }
    QMenuBar::item:pressed { background-color: #b8cadf; }

    QMenu { background-color: #f8f9fc; color: #1a1a2e; border: 1px solid #b0bcd0; border-radius: 6px; padding: 4px; }
    QMenu::item { padding: 5px 24px 5px 16px; border-radius: 3px; }
    QMenu::item:selected { background-color: #d0e4f4; color: #1a1a2e; }
    QMenu::separator { height: 1px; background: #d0d8e4; margin: 4px 8px; }

    /* ── Tab bar ── */
    QTabWidget::pane { border: 1px solid #c0c8d8; border-radius: 4px; }
    QTabBar::tab {
        background-color: #dce4f0; color: #555; padding: 7px 12px;
        border: 1px solid #c0c8d8; margin: 1px; border-radius: 4px 4px 0 0;
        min-width: 70px;
    }
    QTabBar::tab:selected { background-color: #ccd8f0; color: #1a1a2e; border-bottom: 2px solid #1a6bb0; font-weight: bold; }
    QTabBar::tab:hover:!selected { background-color: #d0dcea; color: #333; }

    /* ── Header ── */
    QHeaderView::section {
        background-color: #dce4f0; color: #1a1a2e; padding: 5px 8px;
        border: none; border-right: 1px solid #c0c8d8; border-bottom: 1px solid #c0c8d8;
        font-weight: bold;
    }
    QHeaderView::section:hover { background-color: #ccd8f0; }

    /* ── Dock widgets ── */
    QDockWidget { font-weight: bold; }
    QDockWidget::title {
        background-color: #dce4f0; padding: 6px 8px;
        border-bottom: 2px solid #1a6bb0; color: #1a3060; font-weight: bold;
    }
    QDockWidget::close-button, QDockWidget::float-button { background: transparent; border: none; padding: 2px; }
    QDockWidget::close-button:hover, QDockWidget::float-button:hover { background-color: #c0ccdc; border-radius: 3px; }

    /* ── Tooltip ── */
    QToolTip {
        background-color: #fffef0; color: #1a1a2e;
        border: 1px solid #1a6bb0; padding: 4px 8px;
        border-radius: 4px; font-size: 10px;
    }

    /* ── Status bar ── */
    QStatusBar { background-color: #dce4f0; color: #444; border-top: 1px solid #c0c8d8; padding: 2px 8px; font-size: 10px; }
    QStatusBar::item { border: none; }

    /* ── Checkboxes & Radio ── */
    QCheckBox { color: #1a1a2e; spacing: 6px; }
    QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid #b0bcd0; border-radius: 3px; background: #fff; }
    QCheckBox::indicator:checked { background-color: #1a6bb0; border-color: #1a6bb0; }
    QCheckBox::indicator:hover { border-color: #7899c8; }
    QRadioButton { color: #1a1a2e; spacing: 6px; }
    QRadioButton::indicator { width: 14px; height: 14px; border-radius: 7px; border: 2px solid #b0bcd0; background: #fff; }
    QRadioButton::indicator:checked { background-color: #1a6bb0; border-color: #1a6bb0; }

    /* ── Scroll area ── */
    QScrollArea { border: none; }

    /* ── Frame separators ── */
    QFrame[frameShape="4"], QFrame[frameShape="5"] { color: #c0c8d8; }
    """

    DARK = """
    /* ── Base ── */
    QWidget {
        background-color: #111a22;
        color: #e0e8ed;
        font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif;
    }
    QMainWindow, QDialog {
        background-color: #111a22;
    }

    /* ── GroupBox ── */
    QGroupBox {
        background-color: #1a2732;
        border: 1px solid #43515e;
        border-radius: 6px;
        margin-top: 10px;
        padding-top: 6px;
        font-weight: bold;
    }
    QGroupBox::title {
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 10px;
        padding: 2px 6px;
        color: #99cced;
        background-color: #111a22;
        border-radius: 3px;
    }

    /* ── Labels ── */
    QLabel {
        background-color: transparent;
        color: #e0e8ed;
    }

    /* ── Inputs ── */
    QLineEdit, QTextEdit, QPlainTextEdit {
        background-color: #10171e;
        border: 1px solid #43515e;
        border-radius: 4px;
        padding: 4px 6px;
        color: #e0e8ed;
        selection-background-color: #2a4a7a;
    }
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus {
        border: 1px solid #5588cc;
        background-color: #1a1a30;
    }
    QLineEdit:read-only { background-color: #1a1a28; color: #888; }

    QComboBox {
        background-color: #10171e;
        border: 1px solid #43515e;
        border-radius: 4px;
        padding: 4px 6px;
        color: #e0e8ed;
        min-height: 24px;
    }
    QComboBox:focus { border: 1px solid #5588cc; }
    QComboBox::drop-down { border: none; width: 20px; }
    QComboBox::down-arrow { image: none; width: 0; height: 0;
        border-left: 4px solid transparent; border-right: 4px solid transparent;
        border-top: 5px solid #888; margin-right: 4px; }
    QComboBox QAbstractItemView {
        background-color: #111a22; border: 1px solid #43515e;
        selection-background-color: #2a4a7a; color: #e0e8ed;
    }

    QSpinBox, QDoubleSpinBox {
        background-color: #10171e;
        border: 1px solid #43515e;
        border-radius: 4px;
        padding: 3px 6px;
        color: #e0e8ed;
    }
    QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #5588cc; }

    /* ── Buttons ── */
    QPushButton {
        background-color: #23313d;
        border: 1px solid #43515e;
        border-radius: 4px;
        padding: 5px 12px;
        color: #e0e8ed;
        font-weight: 500;
        min-height: 26px;
    }
    QPushButton:hover { background-color: #343450; border-color: #6670a0; }
    QPushButton:pressed { background-color: #1e1e30; }
    QPushButton:checked { background-color: #1a4a1a; color: #88ee88; border: 2px solid #44cc44; }
    QPushButton:disabled { background-color: #1e1e2a; color: #556; border-color: #333; }
    QPushButton[class="primary"] {
        background-color: #1a4a8a; color: #e0f0ff;
        border: 1px solid #4a8adf; border-radius: 4px;
        padding: 6px 16px; font-weight: bold;
    }
    QPushButton[class="primary"]:hover { background-color: #2a5a9a; border-color: #66aaff; }
    QPushButton[class="primary"]:pressed { background-color: #103070; }
    QPushButton[class="primary"]:disabled { background-color: #1a2a40; color: #556; }

    QToolButton {
        background-color: #23313d; border: 1px solid #43515e;
        border-radius: 4px; padding: 5px 8px; color: #e0e8ed;
    }
    QToolButton:hover { background-color: #343450; border-color: #6670a0; }
    QToolButton:pressed { background-color: #1e1e30; }
    QToolButton:checked { background-color: #1a4a1a; color: #88ee88; border: 2px solid #44cc44; }

    /* ── Progress ── */
    QProgressBar {
        border: 1px solid #43515e; border-radius: 4px;
        background: #10171e; text-align: center; color: #aaa;
    }
    QProgressBar::chunk { background: #4a9eff; border-radius: 3px; }

    /* ── Lists & Tables ── */
    QListWidget, QTreeWidget, QTableWidget {
        background-color: #10171e; border: 1px solid #43515e;
        border-radius: 4px; outline: none;
    }
    QListWidget::item { padding: 3px 6px; border-radius: 3px; }
    QListWidget::item:hover { background-color: #252545; }
    QListWidget::item:selected { background-color: #2a4a7a; color: #e0f0ff; }

    /* ── Scroll bars ── */
    QScrollBar:vertical { background: #10171e; width: 10px; border-radius: 5px; margin: 0; }
    QScrollBar::handle:vertical { background: #43515e; min-height: 20px; border-radius: 5px; }
    QScrollBar::handle:vertical:hover { background: #6670a0; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
    QScrollBar:horizontal { background: #10171e; height: 10px; border-radius: 5px; margin: 0; }
    QScrollBar::handle:horizontal { background: #43515e; min-width: 20px; border-radius: 5px; }
    QScrollBar::handle:horizontal:hover { background: #6670a0; }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }

    /* ── Splitter ── */
    QSplitter::handle { background: #344550; }
    QSplitter::handle:hover { background: #4a9eff; }
    QSplitter::handle:horizontal { width: 4px; }
    QSplitter::handle:vertical { height: 4px; }

    /* ── Menu bar ── */
    QMenuBar { background-color: #10171e; color: #e0e8ed; border-bottom: 1px solid #344550; padding: 2px; }
    QMenuBar::item { padding: 4px 10px; border-radius: 4px; }
    QMenuBar::item:selected { background-color: #252545; }
    QMenuBar::item:pressed { background-color: #2a2a50; }

    QMenu { background-color: #1e1e30; color: #e0e8ed; border: 1px solid #43515e; border-radius: 6px; padding: 4px; }
    QMenu::item { padding: 5px 24px 5px 16px; border-radius: 3px; }
    QMenu::item:selected { background-color: #2a3a6a; color: #e0f0ff; }
    QMenu::separator { height: 1px; background: #344550; margin: 4px 8px; }

    /* ── Tab bar ── */
    QTabWidget::pane { border: 1px solid #344550; border-radius: 4px; }
    QTabBar::tab {
        background-color: #1a2732; color: #b6c5cf; padding: 7px 12px;
        border: 1px solid #344550; margin: 1px; border-radius: 4px 4px 0 0;
        min-width: 70px;
    }
    QTabBar::tab:selected { background-color: #253849; color: #e0e8ed; border-bottom: 2px solid #4a9eff; font-weight: bold; }
    QTabBar::tab:hover:!selected { background-color: #2e2e48; color: #bbb; }

    /* ── Header ── */
    QHeaderView::section {
        background-color: #1a2732; color: #aaa; padding: 5px 8px;
        border: none; border-right: 1px solid #344550; border-bottom: 1px solid #344550;
        font-weight: bold;
    }
    QHeaderView::section:hover { background-color: #253849; color: #e0e8ed; }

    /* ── Dock widgets ── */
    QDockWidget { font-weight: bold; }
    QDockWidget::title {
        background-color: #10171e; padding: 6px 8px;
        border-bottom: 2px solid #4a9eff; color: #a0c0ff; font-weight: bold;
    }
    QDockWidget::close-button, QDockWidget::float-button { background: transparent; border: none; padding: 2px; }
    QDockWidget::close-button:hover, QDockWidget::float-button:hover { background-color: #2a2a44; border-radius: 3px; }

    /* ── Tooltip ── */
    QToolTip {
        background-color: #1e1e30; color: #e0e8ed;
        border: 1px solid #4a9eff; padding: 4px 8px;
        border-radius: 4px; font-size: 10px;
    }

    /* ── Status bar ── */
    QStatusBar { background-color: #10171e; color: #888; border-top: 1px solid #344550; padding: 2px 8px; font-size: 10px; }
    QStatusBar::item { border: none; }

    /* ── Checkboxes & Radio ── */
    QCheckBox { color: #e0e8ed; spacing: 6px; }
    QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid #43515e; border-radius: 3px; background: #10171e; }
    QCheckBox::indicator:checked { background-color: #4a9eff; border-color: #4a9eff; }
    QCheckBox::indicator:hover { border-color: #6670a0; }
    QRadioButton { color: #e0e8ed; spacing: 6px; }
    QRadioButton::indicator { width: 14px; height: 14px; border-radius: 7px; border: 2px solid #43515e; background: #10171e; }
    QRadioButton::indicator:checked { background-color: #4a9eff; border-color: #4a9eff; }

    /* ── Scroll area ── */
    QScrollArea { border: none; }

    /* ── Frame separators ── */
    QFrame[frameShape="4"], QFrame[frameShape="5"] { color: #344550; }
    """


class MainWindow(QMainWindow):
    textScaleChanged = pyqtSignal()
    def __init__(self):
        
        super().__init__()

        self.TextScale = TextScale()
        self.text_scale = TextScale.MD
        
        menubar = self.menuBar()

        view_menu = menubar.addMenu("View")
        theme_menu = view_menu.addMenu("Theme")

        self.light_action = QAction("Light", self, checkable=True)
        self.dark_action = QAction("Dark", self, checkable=True)

        theme_group = QActionGroup(self)
        theme_group.setExclusive(True)

        theme_group.addAction(self.light_action)
        theme_group.addAction(self.dark_action)

        theme_menu.addAction(self.light_action)
        theme_menu.addAction(self.dark_action)

        self.light_action.triggered.connect(lambda: self.setTheme("light"))
        self.dark_action.triggered.connect(lambda: self.setTheme("dark"))

        # ---- Debug menu ----
        debug_menu = menubar.addMenu("Debug")
        self.debug_action = QAction("Enable Debug Output", self, checkable=True)
        self.debug_action.setChecked(_engine_utils.DEBUG)
        self.debug_action.setToolTip(
            "Print verbose engine messages to the console (useful for diagnosing crashes)"
        )
        self.debug_action.toggled.connect(_engine_utils.set_debug)
        debug_menu.addAction(self.debug_action)


        self.setWindowTitle("DMSim · Encounter workspace")
        self.resize(QApplication.primaryScreen().availableGeometry().size().boundedTo(QtCore.QSize(1400, 900)))

        # ---- Central widget ----
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)

        # ---- Tabs ----
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.tabBar().setObjectName("navigation")
        layout.addWidget(self.tabs)

        # ---- Tabs ----
        self.char_store = CharacterStore()
        self.character_editor = CharacterEditor(self.char_store)

        # ---- Monsters tab ----
        self.monster_store = MonsterStore()
        self.monster_editor = MonsterEditor(self.monster_store)

        self.encounter_store = EncounterStore()
        self.encounter_builder = EncounterBuilderTab(self.startEncounter, self, self.char_store, self.monster_store, self.encounter_store)

        self.spell_editor = SpellEditorTab()

        self.tabs.addTab(self.character_editor, "Characters")
        self.tabs.addTab(self.encounter_builder, "Encounters")
        self.tabs.addTab(self.monster_editor, "Monsters")
        self.tabs.addTab(self.spell_editor, "Spells")

        # Keep reference so it doesn’t get GC’d
        self.map_window = None

        # signals
        self.textScaleChanged.connect(self.character_editor.applyFonts)
        self.textScaleChanged.connect(self.encounter_builder.applyFonts)
        self.textScaleChanged.connect(self.monster_editor.applyFonts)
        self.textScaleChanged.connect(self.spell_editor.applyFonts)
        self.spell_editor.spellsChanged.connect(self.character_editor.refresh_spells)
        self.spell_editor.spellsChanged.connect(self.monster_editor.refresh_spells)
        self.character_editor.characterSaved.connect(self.encounter_builder.character_saved)

        # Install event filter so the main window can capture Ctrl+Wheel
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)


        # ---- Status bar ----
        self._status_bar = self.statusBar()
        self._status_bar.showMessage("Ready", 3000)

        # ---- Keyboard shortcuts ----
        QShortcut(QKeySequence("Ctrl+="), self, lambda: self._adjust_text_scale(1))
        QShortcut(QKeySequence("Ctrl++"), self, lambda: self._adjust_text_scale(1))
        QShortcut(QKeySequence("Ctrl+-"), self, lambda: self._adjust_text_scale(-1))
        QShortcut(QKeySequence("Ctrl+0"), self, lambda: self.setTextScale(TextScale.MD))
        QShortcut(QKeySequence("Ctrl+T"), self,
                  lambda: self.setTheme("light" if self.current_theme == "dark" else "dark"))

        # ---- Restore persisted window state (geometry, theme, scale, tab) ----
        self._settings = QSettings("DMSim", "DMSim")
        self._restore_state()

    def setTextScale(self, scale):
        self.text_scale = scale
        base_size = TextScale.size(scale)

        # findChildren already visits every descendant, including nested layouts.
        for widget in [self, *self.findChildren(QWidget)]:
            font = widget.font()
            font.setPointSize(base_size)
            widget.setFont(font)
        self.textScaleChanged.emit()

    def setTheme(self, theme_name):
        dark = theme_name == "dark"
        self.current_theme = "dark" if dark else "light"
        self.dark_action.setChecked(dark)
        self.light_action.setChecked(not dark)
        accent = "#efc38c" if dark else "#84501b"
        QApplication.instance().setStyleSheet((AppThemes.DARK if dark else AppThemes.LIGHT) + """
            QTabBar#navigation::tab { padding: 10px 22px; }
            QTabBar#navigation::tab:selected { border-bottom: 3px solid ACCENT; }
            QLabel#difficulty { color: ACCENT; font-weight: bold; padding: 4px; }
            QLineEdit#draftTitle { font-size: 18px; font-weight: bold; padding: 7px; }
            QPushButton:focus { border: 1px solid ACCENT; }
            QPushButton#openMap { background: #efc38c; border: 1px solid #c69c67;
                                  color: #211b15; font-weight: bold; padding: 6px 20px; }
            QPushButton#openMap:hover { background: #ffdaab; }
            QPushButton#openMap:pressed { background: #daa465; }
        """.replace("ACCENT", accent))

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            if QApplication.keyboardModifiers() & Qt.ControlModifier:
                delta = event.angleDelta().y()

                if delta and isinstance(obj, QWidget) and obj.window() is self:
                    self._adjust_text_scale(1 if delta > 0 else -1)
                else:
                    return False
                return True  # stop normal scrolling

        return False


    def _adjust_text_scale(self, delta: int):
        scale_values = [TextScale.XS, TextScale.SM, TextScale.MD, TextScale.LG, TextScale.XL]
        idx = scale_values.index(self.text_scale) if self.text_scale in scale_values else 2
        new_idx = max(0, min(len(scale_values) - 1, idx + delta))
        self.setTextScale(scale_values[new_idx])

    def _restore_state(self):
        s = self._settings
        geom = s.value("geometry")
        if geom:
            self.restoreGeometry(geom)
        self.encounter_builder.set_recent(s.value("recentEncounters", [], type=list))
        theme = s.value("theme", "dark")
        self.setTheme(theme)
        scale = s.value("textScale", TextScale.MD, type=int)
        self.setTextScale(scale if scale in TextScale.SCALE_MAP else TextScale.MD)
        tab = s.value("lastTab", 1, type=int)
        if 0 <= tab < self.tabs.count():
            self.tabs.setCurrentIndex(tab)

    def closeEvent(self, event):
        if not self.encounter_builder.can_discard():
            event.ignore()
            return
        s = self._settings
        s.setValue("geometry", self.saveGeometry())
        s.setValue("theme", self.current_theme)
        s.setValue("textScale", self.text_scale)
        s.setValue("lastTab", self.tabs.currentIndex())
        s.setValue("recentEncounters", self.encounter_builder._recent)
        super().closeEvent(event)

    def show_status(self, message: str, timeout: int = 4000):
        """Show a message in the main window status bar."""
        self._status_bar.showMessage(message, timeout)

    def startEncounter(self, controller=None, save_data=None):
        if controller is None:
            QMessageBox.warning(self, "Error", "Invalid encounter setup")
            return

        old = self.map_window
        if old and old.isVisible():
            answer = QMessageBox.question(
                self, "Replace open encounter?",
                "Unsaved changes to the open map will be lost. Continue?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
        candidate = None
        try:
            candidate = MapWidget(controller)
            if save_data is not None:
                saved_grid = save_data["encounter"].map
                if saved_grid._coord_list != candidate.myEncounter.map._coord_list:
                    raise ValueError("Map dimensions do not match the saved grid. Select the original map.")
                candidate.restore_from_save(save_data)
        except Exception:
            if candidate is not None:
                candidate.close()
                candidate.deleteLater()
            if old:
                old.controller._refresh_roll_provider()
            else:
                from engine.dice import clear_roll_provider
                clear_roll_provider()
            raise
        if old and not old.close():
            old.controller._refresh_roll_provider()
            candidate.deleteLater()
            return
        if old:
            old.deleteLater()
        self.map_window = candidate
        candidate.simulate_layout_action.triggered.connect(
            lambda: self.encounter_builder.simulate_prepared(candidate))
        candidate.show()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DMSim — D&D Combat Simulator")
    parser.add_argument(
        "--debug", action="store_true",
        help="Enable verbose debug output from the engine during a run"
    )
    args, qt_args = parser.parse_known_args()

    if args.debug:
        _engine_utils.set_debug(True)

    app = QApplication(qt_args or sys.argv[:1])

    window = MainWindow()
    if args.debug:
        window.debug_action.setChecked(True)
    window.setWindowIcon(QtGui.QIcon(str(_root / 'DM_Sim_Icon.png')))
    window.show()

    app.exec()


