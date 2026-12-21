'''
Things to work on:


    MODEL CHANGES ***************************************************************************
    melee still calling nearestHex when inside melee range
    
    spells like harm isnt doing damage if it passes??


    Make custom player spells (currently just assumes you have access to all spells)
        this will also make the turnchoice faster 

    Eventually, check that model sim actually works and calls all of the same methods as interactive
        finding a lot of errors in the model while playing out (best choice is always the best choice)

    add specific status effects to characters during their turn
        a lot of work here
    
    add unique spell interaction (outside of basic)
        bonus actions
        concentration
        hex like spells

    create walls?

    create method for adding in new characters in the middle of combat

    sorceror broke


    GUI CHANGES *****************************************************************************

    

    allow moving chars before combat starts
        must call GV moveActors for all characters
    create interface for adding walls?
        might want to have an encounter builder?
        create a way to run one encounter immediately after the other
    
    save encounter

    prevent doAction if error occurs with warning of that error?

    pop up on end turn if you havent taken an action or have move left


    If i move the char on the map without pressing move or take turn we unsync the two maps

    add party & enemy health bar?
    
    show calc action mod??

    properly get changing action drop box reset hex colors and untoggle spell area button if checked

    
    

    might want to move add/remove red line to before move as its not centering icons

    Add/remove is hard coded thickness? (overtime it is making the icon turn into a square)
    
    

    create gui for character actions 
        auto-roll or manual
        
    

    Create warning for oportunity attacks

    Add distance calc feature

    
    code management *****************************************************************************
    

    restructure code files and create place methods and classes in appropiate files
        create main file
        create actual main GUI
            rebuild dnd_character_builder.py

    
    
'''


import copy
import json
import pickle
from collections import deque

import os

import sys
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QSizePolicy, QTextEdit, QCheckBox, QMenuBar, QMenu, QAction,
    QLabel, QPushButton, QLineEdit, QScrollArea, QFrame, QProgressBar, QComboBox, QSplitter, QSplitterHandle, QGroupBox,
    QMainWindow, QDockWidget, QToolBar, QMessageBox,
    QDialog, QFormLayout, QDialogButtonBox, QSpinBox, QColorDialog,
)
from PyQt5.QtGui import QStandardItemModel, QStandardItem, QFont
from PyQt5.QtWidgets import QActionGroup
from engine import environment

from PyQt5.QtGui import QPixmap, QIcon

from PyQt5.QtWidgets import QApplication, QPushButton, QMainWindow, QWidget, QVBoxLayout, QDockWidget, QToolBar
from PyQt5.QtCore import QSize, Qt, QEvent, QTimer

from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPolygonItem
from PyQt5.QtCore import Qt, QPointF, QRectF, QSizeF, pyqtSignal
from PyQt5.QtGui import QPixmap, QPen, QPolygonF, QPainter, QPainterPath, QBitmap, QColor, QBrush
import math
from scipy import spatial
import numpy as np
import sys
from functools import lru_cache
import pathlib
import re
_root = pathlib.Path(__file__).parent.parent
if getattr(sys, 'frozen', False):
    import app_paths as _ap
    _root = _ap.APP_ROOT
sys.path.insert(1, str(_root))
from model.player import createPartyList, Player
from model.monster import createMonsterList, Monster
from engine.targeting import drawLine, calcMoveHexes, hex_calc_line, hex_calc_hexes, hex_calc_square
from engine.size_utils import get_actor_anchor_index
from model.Interactive.interactiveEncounter import interactiveEncounter
from dialogs import ManualRollDialog, ManualRollersDialog, ManualActionsDialog, SetStatsDialog, DamageTrackerDialog


_UNKNOWN_IMAGE = str(_root / "App" / "unknown.jpg")
_DEFAULT_MAP = str(_root / "App" / "Maps" / "TestingMap.webp")
_OUTLINE_THICKNESS = 3   # pixels added per side by addRedOutline
_ICON_RENDER_PX = 96    # minimum icon storage resolution for sharp zoom-in


def _get_actor_pixmap(actor) -> "QPixmap":
    """Return QPixmap for an actor, falling back to the unknown placeholder."""
    image = getattr(actor, "Image", None)
    if image:
        for path in (str(_root) + image, image):
            if os.path.isfile(path):
                pixmap = QPixmap(path)
                if not pixmap.isNull():
                    return pixmap

    # A readable token even when a campaign's portrait files are unavailable.
    size = _ICON_RENDER_PX
    token = QPixmap(size, size)
    token.fill(Qt.transparent)
    painter = QPainter(token)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor("#186355" if actor.is_player else "#904735"))
    painter.setPen(QPen(QColor("#f2ddbb"), 4))
    painter.drawEllipse(3, 3, size - 6, size - 6)
    words = actor.name.split()
    initials = "".join(w[0] for w in words[:2]).upper() or "?"
    if len(words) == 1:
        initials = words[0][:2].upper()
    if len(words) > 1 and words[-1].isdigit():
        initials = initials[0] + words[-1]
    font = QFont("Segoe UI")
    font.setBold(True)
    font.setPixelSize(38 if len(initials) <= 2 else 26)
    painter.setFont(font)
    painter.setPen(Qt.white)
    painter.drawText(token.rect(), Qt.AlignCenter, initials)
    painter.end()
    return token


class TextScale:
    BASE = 12  # <-- change this to scale everything

    XS  = 0.85
    SM  = 1.0
    MD  = 1.15
    LG  = 1.35
    XL  = 1.6
    XXL = 2.0
    max_BASE = 24
    min_BASE = 6

    @classmethod
    def size(cls, multiplier):
        return int(cls.BASE * multiplier)
    
    @classmethod
    def increase(self):
        self.BASE = min(self.BASE + .2, self.max_BASE)

    @classmethod
    def decrease(self):
        self.BASE = max(self.BASE - .2, self.min_BASE)


        

from PyQt5.QtGui import QFont

def set_font(widget, size, weight=QFont.Normal, monospace=False):
    if monospace:
        font = QFont("Consolas")
    else:
        font = widget.font()

    font.setPointSize(size)
    font.setWeight(weight)
    widget.setFont(font)


class WallEditorDialog(QDialog):
    """Dialog for editing wall properties: color, destructibility, HP, AC."""

    def __init__(self, existing: dict = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Wall Properties")
        self.setMinimumWidth(300)
        existing = existing or {}

        layout = QVBoxLayout(self)
        form = QFormLayout()

        # Color picker
        self._color = existing.get('color', '#707070')
        self._color_btn = QPushButton()
        self._color_btn.setFixedHeight(28)
        self._color_btn.setStyleSheet(f"background-color: {self._color};")
        self._color_btn.clicked.connect(self._pick_color)
        form.addRow("Wall Color:", self._color_btn)

        # Destructible toggle
        self._destructible_cb = QCheckBox("Destructible")
        self._destructible_cb.setChecked(bool(existing.get('destructible', False)))
        self._destructible_cb.toggled.connect(self._on_destructible_toggled)
        form.addRow("", self._destructible_cb)

        # HP
        self._hp_spin = QSpinBox()
        self._hp_spin.setRange(1, 9999)
        self._hp_spin.setValue(int(existing.get('hp') or 27))
        form.addRow("Hit Points:", self._hp_spin)

        # AC
        self._ac_spin = QSpinBox()
        self._ac_spin.setRange(1, 30)
        self._ac_spin.setValue(int(existing.get('ac') or 15))
        form.addRow("Armor Class:", self._ac_spin)

        layout.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

        # Enable/disable HP+AC fields based on current checkbox state
        self._on_destructible_toggled(self._destructible_cb.isChecked())

    def _pick_color(self):
        color = QColorDialog.getColor(QColor(self._color), self, "Choose Wall Color")
        if color.isValid():
            self._color = color.name()
            self._color_btn.setStyleSheet(f"background-color: {self._color};")

    def _on_destructible_toggled(self, checked: bool):
        self._hp_spin.setEnabled(checked)
        self._ac_spin.setEnabled(checked)

    def get_values(self) -> dict:
        destructible = self._destructible_cb.isChecked()
        return {
            'color': self._color,
            'destructible': destructible,
            'hp': self._hp_spin.value() if destructible else None,
            'ac': self._ac_spin.value() if destructible else None,
        }


class CustomGraphicsView(QGraphicsView):
    affectedSaved = pyqtSignal(list)
    walls_changed = pyqtSignal(set)   # emitted with the new wall index set
    fog_changed = pyqtSignal(set)     # emitted with updated fog index set
    target_area_changed = pyqtSignal(set)  # emitted with highlighted hex indices (empty = cleared)

    def __init__(self, encounter):
        super().__init__()

        self.scene = QGraphicsScene()
        self.setScene(self.scene)

        self.spellAreaCheck = False
        self.spellAreaType = None
        self.spellRange = None
        self.spellDistance = None
        self.encounter = encounter
        self.curActor = None
        self.curMoveCoords = None
        self._clean_pixmaps: dict = {}     # QGraphicsPixmapItem -> outline-free QPixmap
        self._original_pixmaps: dict = {} # QGraphicsPixmapItem -> raw unclipped QPixmap (never overwritten)

        self.wall_mode = False
        self.terrain_brush = None
        self._wall_indices: set = set()
        self._wall_drag_adding: bool = True   # True = painting walls, False = erasing
        self._wall_edit_mode: bool = False    # True = selecting walls for editing
        self._selected_wall_indices: set = set()  # walls selected for editing

        # Wall mode overlay toolbar (top-right of view)
        self._wall_toolbar = QFrame(self)
        self._wall_toolbar.setStyleSheet(
            "QFrame { background: rgba(30,30,40,220); border: 1px solid #555; border-radius: 6px; }"
        )
        tbl = QHBoxLayout(self._wall_toolbar)
        tbl.setContentsMargins(6, 4, 6, 4)
        tbl.setSpacing(6)

        self._wall_create_btn = QPushButton("Create")
        self._wall_create_btn.setCheckable(True)
        self._wall_create_btn.setChecked(True)
        self._wall_create_btn.setStyleSheet(
            "QPushButton { color: #eee; border: 1px solid #555; border-radius: 4px; padding: 3px 8px; }"
            "QPushButton:checked { background-color: #1a6a1a; color: #ffffff; border: 2px solid #44cc44; }"
        )
        self._wall_delete_btn = QPushButton("Delete")
        self._wall_delete_btn.setCheckable(True)
        self._wall_delete_btn.setStyleSheet(
            "QPushButton { color: #eee; border: 1px solid #555; border-radius: 4px; padding: 3px 8px; }"
            "QPushButton:checked { background-color: #7a1a1a; color: #ffffff; border: 2px solid #ff4444; }"
        )
        self._wall_edit_btn = QPushButton("Edit")
        self._wall_edit_btn.setCheckable(True)
        self._wall_edit_btn.setStyleSheet(
            "QPushButton { color: #eee; border: 1px solid #555; border-radius: 4px; padding: 3px 8px; }"
            "QPushButton:checked { background-color: #6a5a1a; color: #ffffff; border: 2px solid #ffcc44; }"
        )

        self._wall_create_btn.clicked.connect(self._wall_mode_create)
        self._wall_delete_btn.clicked.connect(self._wall_mode_delete)
        self._wall_edit_btn.clicked.connect(self._wall_mode_edit)

        tbl.addWidget(self._wall_create_btn)
        tbl.addWidget(self._wall_delete_btn)
        tbl.addWidget(self._wall_edit_btn)
        self._wall_toolbar.adjustSize()
        self._wall_toolbar.setVisible(False)
        self._wall_toolbar.setAttribute(Qt.WA_TransparentForMouseEvents, False)

        # Fog of war state
        self.fog_mode = False
        self._fog_indices: set = set()
        self._fog_drag_adding: bool = True
        self._fog_dm_items: dict = {}   # hex_idx -> QGraphicsPolygonItem child overlay
        # Brush size in hex-radii: 0=single, 1=small cluster, 2=medium, 3=large, 4=huge
        self._fog_brush_radius: int = 0

        # Fog mode overlay toolbar (top-right, shares position with wall toolbar since exclusive)
        self._fog_toolbar = QFrame(self)
        self._fog_toolbar.setStyleSheet(
            "QFrame { background: rgba(30,30,40,220); border: 1px solid #555; border-radius: 6px; }"
        )
        ftbl = QHBoxLayout(self._fog_toolbar)
        ftbl.setContentsMargins(6, 4, 6, 4)
        ftbl.setSpacing(6)

        self._fog_create_btn = QPushButton("Create")
        self._fog_create_btn.setCheckable(True)
        self._fog_create_btn.setChecked(True)
        self._fog_create_btn.setStyleSheet(
            "QPushButton { color: #eee; border: 1px solid #555; border-radius: 4px; padding: 3px 8px; }"
            "QPushButton:checked { background-color: #1a6a1a; color: #ffffff; border: 2px solid #44cc44; }"
        )
        self._fog_delete_btn = QPushButton("Delete")
        self._fog_delete_btn.setCheckable(True)
        self._fog_delete_btn.setStyleSheet(
            "QPushButton { color: #eee; border: 1px solid #555; border-radius: 4px; padding: 3px 8px; }"
            "QPushButton:checked { background-color: #7a1a1a; color: #ffffff; border: 2px solid #ff4444; }"
        )

        self._fog_create_btn.clicked.connect(self._fog_mode_create)
        self._fog_delete_btn.clicked.connect(self._fog_mode_delete)

        # Brush-size selector
        _size_lbl = QLabel("Size:")
        _size_lbl.setStyleSheet("color: #ccc; font-size: 12px;")
        self._fog_size_combo = QComboBox()
        self._fog_size_combo.addItems(["Small", "Medium", "Large", "Huge"])
        self._fog_size_combo.setStyleSheet(
            "QComboBox { color: #eee; background: #2a2a3a; border: 1px solid #555; "
            "border-radius: 4px; padding: 2px 6px; min-width: 70px; }"
            "QComboBox QAbstractItemView { color: #eee; background: #2a2a3a; }"
        )
        self._fog_size_combo.currentIndexChanged.connect(self._on_fog_size_changed)

        ftbl.addWidget(self._fog_create_btn)
        ftbl.addWidget(self._fog_delete_btn)
        ftbl.addWidget(_size_lbl)
        ftbl.addWidget(self._fog_size_combo)
        self._fog_toolbar.adjustSize()
        self._fog_toolbar.setVisible(False)
        self._fog_toolbar.setAttribute(Qt.WA_TransparentForMouseEvents, False)

        # Distance mode overlay toolbar (Pathing / Straight-Line toggle)
        self._dist_mode_straight: bool = False   # False = pathing, True = straight-line
        self._dist_toolbar = QFrame(self)
        self._dist_toolbar.setStyleSheet(
            "QFrame { background: rgba(30,30,40,220); border: 1px solid #555; border-radius: 6px; }"
        )
        dtbl = QHBoxLayout(self._dist_toolbar)
        dtbl.setContentsMargins(6, 4, 6, 4)
        dtbl.setSpacing(6)
        _btn_ss = (
            "QPushButton { color: #eee; border: 1px solid #555; border-radius: 4px; padding: 3px 8px; }"
            "QPushButton:checked { background-color: #1a6fa8; color: #fff; border: 2px solid #4ab0ff; }"
        )
        self._dist_path_btn = QPushButton("Pathing")
        self._dist_path_btn.setCheckable(True)
        self._dist_path_btn.setChecked(True)
        self._dist_path_btn.setStyleSheet(_btn_ss)
        self._dist_line_btn = QPushButton("Straight Line")
        self._dist_line_btn.setCheckable(True)
        self._dist_line_btn.setStyleSheet(_btn_ss)
        self._dist_path_btn.clicked.connect(self._dist_use_pathing)
        self._dist_line_btn.clicked.connect(self._dist_use_straight)
        dtbl.addWidget(self._dist_path_btn)
        dtbl.addWidget(self._dist_line_btn)
        self._dist_toolbar.adjustSize()
        self._dist_toolbar.setVisible(False)
        self._dist_toolbar.setAttribute(Qt.WA_TransparentForMouseEvents, False)

        self._persistent_zones: dict = {}  # spell_name -> list[hex_index]

        # Callback to fetch prev-turn data from MapWidget — set by MapWidget after init
        self._prev_turn_lookup = None   # callable(actor) -> dict or None
        self._prev_turn_clear = None    # callable() to clear log + path highlights

        self.info_popup = None
        self.map_item = None
        self.character_items = []
        self.character_objs = []
        self.hex_items = []  # Added hex_items attribute
        self._last_outline_zoom: float = -1.0  # cached zoom level for outline updates
        self.selected_item = None
        self.last_mouse_pos = QPointF()
        self._drag_clicked_hex = None  # hex index within footprint that was clicked
        self._map_obj_ref = None       # reference to the model Map for footprint queries
        self._pre_encounter = False    # True between preCombat and Start Encounter
        self._pre_enc_last_snap_idx = None  # last snapped hex index during pre-encounter drag

        # Multi-select (pre-encounter rubber-band)
        self._multi_selected_items: list = []        # character_items currently multi-selected
        self._rubber_band_start = None               # QPointF (view coords) where drag began
        self._rubber_band_item = None                # QGraphicsRectItem drawn on scene
        self._rubber_band_active: bool = False       # currently drawing the rubber band
        self._multi_drag_active: bool = False        # dragging an entire multi-selection
        self._multi_drag_start_indices: dict = {}    # {item: hex_idx} at drag start
        self.arrayCenters = []

        self.hex_centers_base = []
        self.hex_tree = None

        self.spell_centers = []
        self.spell_tree = None
        self.spell_index = []

        self.setSceneRect(0, 0, self.width(), self.height())
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)

        self.setRenderHints(
            QPainter.Antialiasing
            | QPainter.SmoothPixmapTransform
        )
        self.defaultFill = QColor(22, 48, 72, 20)
        self.moveFill = QColor(0, 255, 0, 50)
        self.coneFill = QColor(255, 0, 0, 50)
        self.wallFill = QColor(80, 50, 20, 220)   # dark brown — always on top
        self.fogFill  = QColor(80, 80, 100, 110)  # dim grey-blue — DM fog overlay (semi-transparent)
        self.persistFill = QColor(255, 140, 0, 130)  # orange — persistent spell zones
        self.distStartFill = QColor(0, 220, 220, 160)   # cyan — distance start hex
        self.distPathFill = QColor(180, 180, 180, 80)   # dim grey — path route
        self.prevTurnPathFill = QColor(120, 80, 200, 100)  # purple — previous turn path
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)

        self.affected = None

        # Distance-calc mode state
        self._dist_mode = False
        self._dist_start_idx = None
        self._dist_path_indices: list = []

        # Overlay label (bottom-left) for displaying calculated distance
        self._dist_label = QLabel("", self)
        self._dist_label.setStyleSheet(
            "background: rgba(20,20,30,200); color: #e0e0e0; "
            "font-size: 15px; font-weight: bold; padding: 6px 10px; "
            "border-radius: 6px;"
        )
        self._dist_label.setVisible(False)
        self._dist_label.setAttribute(Qt.WA_TransparentForMouseEvents)

    def setCurTurn(self, actor):
        # Remove outline from the previous actor and restore its centered position
        if self.curActor is not None and self.curActor in self.character_objs:
            old_idx = self.character_objs.index(self.curActor)
            old_item = self.character_items[old_idx]
            clean = self._clean_pixmaps.get(old_item)
            if clean is not None:
                old_item.setPixmap(clean)
                # Undo the position shift — offset is in scene units (stored px * scale)
                pos = old_item.pos()
                shift = _OUTLINE_THICKNESS * old_item.scale()
                old_item.setPos(pos.x() + shift, pos.y() + shift)

        self.curActor = actor

        # Apply outline to the new actor and shift its position to stay centered
        if actor is not None and actor in self.character_objs:
            new_idx = self.character_objs.index(actor)
            new_item = self.character_items[new_idx]
            clean = self._clean_pixmaps.get(new_item)
            if clean is not None:
                outlined = self.addRedOutline(clean)
                new_item.setPixmap(outlined)
                # Outline adds thickness pixels on each side; shift up-left to keep center
                pos = new_item.pos()
                shift = _OUTLINE_THICKNESS * new_item.scale()
                new_item.setPos(pos.x() - shift, pos.y() - shift)

    def setCurMoveCoords(self, indexes):
        self.curMoveCoords = indexes

        # Reset all hex colors to default
        self.setHexColors(self.defaultFill, [i for i in range(len(self.hex_items))])

        # Highlight the newly allowed movement hexes
        self.setHexColors(self.moveFill, indexes)

        # Persistent spell zones render above movement highlights
        for idxs in self._persistent_zones.values():
            self.setHexColors(self.persistFill, idxs)

        # Walls always render on top
        if self._wall_indices:
            self.setHexColors(self.wallFill, list(self._wall_indices))

        # Rebuild the snap tree here
        self.build_snap_tree(indexes)

    def add_persistent_zone(self, spell_name: str, hex_indices: list):
        """Color and track a persistent spell zone."""
        self._persistent_zones[spell_name] = list(hex_indices)
        self.setHexColors(self.persistFill, hex_indices)

    def remove_persistent_zone(self, spell_name: str):
        """Remove a persistent zone and refresh hex colors."""
        if spell_name in self._persistent_zones:
            del self._persistent_zones[spell_name]
        # Refresh: reset + reapply movement + remaining zones + walls
        self.setHexColors(self.defaultFill, list(range(len(self.hex_items))))
        if self.curMoveCoords:
            self.setHexColors(self.moveFill, self.curMoveCoords)
        for idxs in self._persistent_zones.values():
            self.setHexColors(self.persistFill, idxs)
        if self._wall_indices:
            self.setHexColors(self.wallFill, list(self._wall_indices))

    # ------------------------------------------------------------------
    # Wall mode toolbar
    # ------------------------------------------------------------------

    def show_wall_toolbar(self, visible: bool):
        """Show or hide the wall mode overlay toolbar."""
        self._wall_toolbar.setVisible(visible)
        if visible:
            self._position_wall_toolbar()

    def _position_wall_toolbar(self):
        """Place the wall toolbar in the top-right of the view."""
        self._wall_toolbar.adjustSize()
        margin = 10
        x = self.width() - self._wall_toolbar.width() - margin
        self._wall_toolbar.move(x, margin)
        self._wall_toolbar.raise_()

    def _wall_mode_create(self):
        self._wall_drag_adding = True
        self._wall_edit_mode = False
        self._wall_create_btn.setChecked(True)
        self._wall_delete_btn.setChecked(False)
        self._wall_edit_btn.setChecked(False)
        self._clear_wall_selection()

    def _wall_mode_delete(self):
        self._wall_drag_adding = False
        self._wall_edit_mode = False
        self._wall_delete_btn.setChecked(True)
        self._wall_create_btn.setChecked(False)
        self._wall_edit_btn.setChecked(False)
        self._clear_wall_selection()

    def _wall_mode_edit(self):
        self._wall_edit_mode = True
        self._wall_edit_btn.setChecked(True)
        self._wall_create_btn.setChecked(False)
        self._wall_delete_btn.setChecked(False)

    def _clear_wall_selection(self):
        """Deselect all selected walls and restore wall fill color."""
        for idx in self._selected_wall_indices:
            if idx in self._wall_indices:
                self.setHexColors(self.wallFill, [idx])
        self._selected_wall_indices.clear()

    def _toggle_wall_selection(self, idx: int):
        """Toggle selection of a wall hex; highlight it with selection color."""
        if idx not in self._wall_indices:
            return
        if idx in self._selected_wall_indices:
            self._selected_wall_indices.discard(idx)
            self.setHexColors(self.wallFill, [idx])
        else:
            self._selected_wall_indices.add(idx)
            self.setHexColors(QColor(255, 200, 50, 200), [idx])  # gold = selected wall

    def _show_wall_edit_dialog(self):
        """Open the wall editor dialog for the currently selected wall(s)."""
        if not self._selected_wall_indices:
            return
        # Gather existing wall_data from the encounter map (if available)
        map_obj = getattr(getattr(self, 'encounter', None), 'map', None)
        existing = {}
        if map_obj and hasattr(map_obj, 'wall_data'):
            # Use data from first selected wall as starting values
            first_idx = next(iter(self._selected_wall_indices))
            first_coord = self._idx_to_wall_coord(first_idx, map_obj)
            if first_coord and first_coord in map_obj.wall_data:
                existing = map_obj.wall_data[first_coord]

        dlg = WallEditorDialog(existing, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return
        result = dlg.get_values()

        if map_obj and hasattr(map_obj, 'wall_data'):
            for idx in self._selected_wall_indices:
                coord = self._idx_to_wall_coord(idx, map_obj)
                if coord:
                    if coord not in map_obj.wall_data:
                        map_obj.wall_data[coord] = {}
                    map_obj.wall_data[coord].update(result)

        # Repaint selected walls with chosen color
        fill_color = QColor(result.get('color', '#707070'))
        fill_color.setAlpha(220)
        for idx in list(self._selected_wall_indices):
            self.setHexColors(fill_color, [idx])
        # Store hex-level color overrides so walls keep custom colors after hex refresh
        if not hasattr(self, '_wall_hex_colors'):
            self._wall_hex_colors: dict = {}
        for idx in self._selected_wall_indices:
            self._wall_hex_colors[idx] = fill_color

        self._clear_wall_selection()

    def _idx_to_wall_coord(self, idx: int, map_obj):
        """Convert a view hex index to the model coord tuple for this wall hex."""
        import math
        if not self.hex_centers_base or idx >= len(self.hex_centers_base):
            return None
        if not hasattr(map_obj, 'radius') or map_obj.radius <= 0:
            return None
        a = 2 * math.pi / 6
        x_mod = map_obj.radius * (1 + math.cos(a))
        y_mod = map_obj.radius * math.sin(a)
        origin_x, origin_y = self.hex_centers_base[0]
        px, py = self.hex_centers_base[idx]
        coord = (map_obj.col_round((px - origin_x) / x_mod),
                 map_obj.col_round((py - origin_y) / y_mod))
        return coord if coord in map_obj._coord_idx else None

    # ------------------------------------------------------------------
    # Fog of war toolbar
    # ------------------------------------------------------------------

    def show_fog_toolbar(self, visible: bool):
        """Show or hide the fog mode overlay toolbar."""
        self._fog_toolbar.setVisible(visible)
        if visible:
            self._position_fog_toolbar()

    def _position_fog_toolbar(self):
        """Place the fog toolbar in the top-right of the view."""
        self._fog_toolbar.adjustSize()
        margin = 10
        x = self.width() - self._fog_toolbar.width() - margin
        self._fog_toolbar.move(x, margin)
        self._fog_toolbar.raise_()

    def _fog_mode_create(self):
        self._fog_drag_adding = True
        self._fog_create_btn.setChecked(True)
        self._fog_delete_btn.setChecked(False)

    def _fog_mode_delete(self):
        self._fog_drag_adding = False
        self._fog_delete_btn.setChecked(True)
        self._fog_create_btn.setChecked(False)

    def _on_fog_size_changed(self, index: int):
        """Map combo index → hex-radius used when painting/erasing fog."""
        # Small=0 → radius 0 (1 hex), Medium=1 → 1, Large=2 → 2, Huge=3 → 3
        self._fog_brush_radius = index

    # ------------------------------------------------------------------
    # Distance mode toolbar
    # ------------------------------------------------------------------

    def show_dist_toolbar(self, visible: bool):
        """Show or hide the distance mode overlay toolbar."""
        self._dist_toolbar.setVisible(visible)
        if visible:
            self._position_dist_toolbar()

    def _position_dist_toolbar(self):
        """Place the distance toolbar in the top-right of the view."""
        self._dist_toolbar.adjustSize()
        margin = 10
        x = self.width() - self._dist_toolbar.width() - margin
        self._dist_toolbar.move(x, margin)
        self._dist_toolbar.raise_()

    def _dist_use_pathing(self):
        self._dist_mode_straight = False
        self._dist_path_btn.setChecked(True)
        self._dist_line_btn.setChecked(False)
        self._dist_start_idx = None
        self._dist_path_indices = []
        self._refresh_hex_colors()
        self._dist_label.setVisible(False)

    def _dist_use_straight(self):
        self._dist_mode_straight = True
        self._dist_line_btn.setChecked(True)
        self._dist_path_btn.setChecked(False)
        self._dist_start_idx = None
        self._dist_path_indices = []
        self._refresh_hex_colors()
        self._dist_label.setVisible(False)

    def _find_straight_line_path(self, start_idx: int, end_idx: int) -> list:
        """Return a straight-line interpolated path (ignores walls) as index list.
        Uses pixel coords and KD-tree for nearest-hex lookup."""
        if not self.hex_centers_base or self.hex_tree is None:
            return [start_idx, end_idx]
        if start_idx >= len(self.hex_centers_base) or end_idx >= len(self.hex_centers_base):
            return [start_idx, end_idx]
        x0, y0 = self.hex_centers_base[start_idx]
        x1, y1 = self.hex_centers_base[end_idx]
        dx, dy = x1 - x0, y1 - y0
        # Use distance in hex-steps as step count
        step_size = self.radius * 1.5 if self.radius > 0 else 1
        steps = max(1, int((dx**2 + dy**2) ** 0.5 / step_size))
        path = [start_idx]
        for i in range(1, steps + 1):
            t = i / steps
            ix = x0 + dx * t
            iy = y0 + dy * t
            dists, idxs = self.hex_tree.query([[ix, iy]], k=1)
            closest = int(idxs[0])
            if path[-1] != closest:
                path.append(closest)
        return path

    def _fog_hex_cluster(self, center_idx: int) -> list[int]:
        """Return all hex indices within _fog_brush_radius hexes of center_idx.

        Uses the KD-tree with a pixel-distance cutoff derived from the hex radius
        so the result is always a compact circular cluster regardless of map scale.
        """
        if self._fog_brush_radius == 0 or self.hex_tree is None:
            return [center_idx]
        # Each hex step ≈ self.radius * 1.5 in horizontal distance for flat-top grids,
        # but using 2 * self.radius per step gives a safe over-estimate that matches
        # distanceCalc behaviour.
        pixel_radius = self._fog_brush_radius * self.radius * 2.0
        cx, cy = self.hex_centers_base[center_idx]
        indices = self.hex_tree.query_ball_point([cx, cy], pixel_radius)
        return indices

    def _add_fog_hex(self, idx: int):
        """Add a dim DM fog overlay to hex idx and record it in _fog_indices."""
        if idx in self._fog_dm_items or idx >= len(self.hex_items):
            return
        hex_item = self.hex_items[idx]
        # Overlay is a child of the hex item so it moves when the map is dragged
        overlay = QGraphicsPolygonItem(hex_item.polygon(), hex_item)
        overlay.setBrush(QBrush(self.fogFill))
        overlay.setPen(QPen(Qt.NoPen))
        overlay.setZValue(0.5)
        overlay.setAcceptedMouseButtons(Qt.NoButton)
        self._fog_dm_items[idx] = overlay
        self._fog_indices.add(idx)

    def _remove_fog_hex(self, idx: int):
        """Remove fog from hex idx."""
        if idx not in self._fog_dm_items:
            return
        overlay = self._fog_dm_items.pop(idx)
        overlay.setParentItem(None)
        if overlay.scene():
            overlay.scene().removeItem(overlay)
        self._fog_indices.discard(idx)

    def _reapply_fog(self):
        """Re-create fog DM overlays after hex grid is redrawn (preserves _fog_indices)."""
        self._fog_dm_items.clear()
        for idx in list(self._fog_indices):
            if idx < len(self.hex_items):
                hex_item = self.hex_items[idx]
                overlay = QGraphicsPolygonItem(hex_item.polygon(), hex_item)
                overlay.setBrush(QBrush(self.fogFill))
                overlay.setPen(QPen(Qt.NoPen))
                overlay.setZValue(0.5)
                overlay.setAcceptedMouseButtons(Qt.NoButton)
                self._fog_dm_items[idx] = overlay
            else:
                self._fog_indices.discard(idx)

    # ------------------------------------------------------------------
    # Distance-calc mode
    # ------------------------------------------------------------------

    # ── Multi-select helpers ─────────────────────────────────────────────────

    def _item_center_scene(self, item) -> 'QPointF':
        """Return the scene-space center point of a QGraphicsItem."""
        r = item.boundingRect()
        return item.mapToScene(r.center())

    def _snap_item_to_hex(self, item, hex_idx: int):
        """Snap a single character item (at pre-encounter scale) to hex_idx."""
        if hex_idx is None or hex_idx >= len(self.hex_centers_base):
            return
        map_offset = self.map_item.pos()
        cx, cy = self.hex_centers_base[hex_idx]
        item_scale = item.scale() if item.scale() != 0 else 1.0
        clean = self._clean_pixmaps.get(item)
        icon_w = (clean.width() * item_scale) if clean else item.boundingRect().width()
        icon_h = (clean.height() * item_scale) if clean else item.boundingRect().height()
        snap_x = cx + map_offset.x() - icon_w / 2
        snap_y = cy + map_offset.y() - icon_h / 2
        if clean is not None:
            actual_w = item.boundingRect().width()
            if actual_w > clean.width():
                snap_x -= _OUTLINE_THICKNESS * item_scale
                snap_y -= _OUTLINE_THICKNESS * item_scale
        item.setPos(snap_x, snap_y)

    def _apply_selection_highlight(self, item, selected: bool):
        """Add or remove a blue selection outline on a character item."""
        from PyQt5.QtGui import QPainter, QColor
        clean = self._clean_pixmaps.get(item)
        if clean is None:
            return
        if selected:
            from PyQt5.QtGui import QPixmap
            outlined = QPixmap(clean.size() + QSize(6, 6))
            outlined.fill(Qt.transparent)
            p = QPainter(outlined)
            p.drawPixmap(3, 3, clean)
            p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
            p.fillRect(outlined.rect(), QColor(100, 149, 237, 140))  # cornflower blue tint
            p.end()
            item.setPixmap(outlined)
        else:
            item.setPixmap(clean)

    def _clear_multi_selection(self):
        """Deselect all multi-selected actors and remove highlights."""
        for it in self._multi_selected_items:
            self._apply_selection_highlight(it, False)
        self._multi_selected_items.clear()

    def _update_rubber_band(self, view_pos):
        """Update the rubber-band rect and highlight actors inside it."""
        from PyQt5.QtCore import QRectF
        start = self._rubber_band_start
        rect_view = QRectF(
            min(start.x(), view_pos.x()), min(start.y(), view_pos.y()),
            abs(view_pos.x() - start.x()), abs(view_pos.y() - start.y())
        )
        scene_rect = self.mapToScene(rect_view.toRect()).boundingRect()

        # Draw / update the rubber-band rectangle on the scene
        if self._rubber_band_item is None:
            from PyQt5.QtGui import QPen, QColor
            self._rubber_band_item = self.scene.addRect(
                scene_rect,
                QPen(QColor(100, 149, 237), 2, Qt.DashLine),
            )
            self._rubber_band_item.setBrush(QColor(100, 149, 237, 40))
            self._rubber_band_item.setZValue(1000)
        else:
            self._rubber_band_item.setRect(scene_rect)

        # Highlight actors inside
        for it in self.character_items:
            center = self._item_center_scene(it)
            inside = scene_rect.contains(center)
            self._apply_selection_highlight(it, inside)

    def _finish_rubber_band(self):
        """Finalise the rubber-band selection."""
        from PyQt5.QtCore import QRectF
        if self._rubber_band_item is not None:
            scene_rect = self._rubber_band_item.rect()
            self.scene.removeItem(self._rubber_band_item)
            self._rubber_band_item = None
            # Commit selection
            self._multi_selected_items = [
                it for it in self.character_items
                if scene_rect.contains(self._item_center_scene(it))
            ]
            # Re-apply highlights cleanly
            for it in self.character_items:
                self._apply_selection_highlight(it, it in self._multi_selected_items)
        self._rubber_band_active = False
        self._rubber_band_start = None

    def _show_group_popup(self, scene_pos):
        """Show a right-click context menu for multi-selected actors."""
        from PyQt5.QtWidgets import QMenu
        menu = QMenu(self)
        group_act = menu.addAction("Group actors")
        clear_act = menu.addAction("Clear selection")
        chosen = menu.exec_(self.mapToGlobal(self.mapFromScene(scene_pos)))
        if chosen == group_act:
            self._group_selected_actors()
        elif chosen == clear_act:
            self._clear_multi_selection()

    def _group_selected_actors(self):
        """Move all multi-selected actors to adjacent hexes around a center."""
        if not self._multi_selected_items or self._map_obj_ref is None:
            return
        from collections import deque
        map_obj = self._map_obj_ref
        coords = list(map_obj.arrayCenters)

        # Find the center hex: average of current actor scene positions
        center_pts = [self._item_center_scene(it) for it in self._multi_selected_items]
        avg_cx = sum(p.x() for p in center_pts) / len(center_pts)
        avg_cy = sum(p.y() for p in center_pts) / len(center_pts)
        from PyQt5.QtCore import QPointF
        center_idx = self._scene_pos_to_hex_idx(QPointF(avg_cx, avg_cy))
        if center_idx is None:
            center_idx = 0

        # Build a set of blocked coords (walls + actors not in selection)
        wall_coords = set(getattr(map_obj, 'walls', set()))
        selected_actors = {
            self.character_objs[self.character_items.index(it)]
            for it in self._multi_selected_items
        }
        blocked_coords = set(wall_coords)
        for coord, occupant in map_obj.arrayCenters.items():
            if occupant != '' and occupant not in selected_actors:
                blocked_coords.add(coord)

        # BFS from center coord to find enough free hexes
        needed = len(self._multi_selected_items)
        center_coord = coords[center_idx]
        visited = {center_coord}
        queue = deque([center_coord])
        free_coords = []
        while queue and len(free_coords) < needed:
            cur = queue.popleft()
            if cur not in blocked_coords:
                free_coords.append(cur)
            for nb_idx in map_obj.neighbors(cur):
                nb_coord = coords[nb_idx] if nb_idx < len(coords) else None
                if nb_coord is not None and nb_coord not in visited:
                    visited.add(nb_coord)
                    queue.append(nb_coord)

        # Assign actors to free hexes
        for it, dest_coord in zip(self._multi_selected_items, free_coords):
            actor = self.character_objs[self.character_items.index(it)]
            map_obj.repositionActor(actor, dest_coord)

        self.loadFromEncounter(self.encounter)
        self._clear_multi_selection()

    def _scene_pos_to_hex_idx(self, scene_pos) -> int | None:
        """Return the hex index nearest to scene_pos using the full hex KD-tree.
        Works regardless of whether a character icon is on top of the hex."""
        if not self.hex_tree or not self.hex_centers_base:
            return None
        if self.map_item is None:
            return None
        map_offset = self.map_item.pos()
        local_x = scene_pos.x() - map_offset.x()
        local_y = scene_pos.y() - map_offset.y()
        _, idx = self.hex_tree.query((local_x, local_y))
        if idx < len(self.hex_items):
            return idx
        return None

    def set_distance_mode(self, active: bool):
        """Enter or exit distance-calculation mode."""
        self._dist_mode = active
        if not active:
            # Clear start highlight and path
            if self._dist_start_idx is not None:
                self.setHexColors(self.defaultFill, [self._dist_start_idx])
                if self.curMoveCoords:
                    if self._dist_start_idx in self.curMoveCoords:
                        self.setHexColors(self.moveFill, [self._dist_start_idx])
            if self._dist_path_indices:
                self._refresh_hex_colors()
            self._dist_start_idx = None
            self._dist_path_indices = []
            self._dist_label.setVisible(False)
            self.unsetCursor()
            self.show_dist_toolbar(False)
        else:
            # Cancel any other exclusive modes
            self.wall_mode = False
            self.spellAreaCheck = False
            self.setCursor(Qt.CrossCursor)
            self._dist_start_idx = None
            self._dist_path_indices = []
            self._dist_label.setVisible(False)
            self.show_dist_toolbar(True)

    def _find_path(self, start_idx: int, end_idx: int) -> list:
        """BFS returning the list of hex indices on the shortest wall-aware path,
        or [] if unreachable. Uses the cached _neighbors_of() and _coord_idx map."""
        from collections import deque
        map_obj = getattr(self.encounter, 'map', None)
        if map_obj is None:
            return []
        if not hasattr(map_obj, '_coord_idx') or not hasattr(map_obj, '_neighbors_of'):
            return []

        coords = map_obj._coord_list
        walls = getattr(map_obj, 'walls', set())
        wall_idx_set = {map_obj._coord_idx[c] for c in walls if c in map_obj._coord_idx}

        # BFS with parent tracking — no movement limit, walls block
        parent = {start_idx: None}
        queue = deque([start_idx])
        while queue:
            cur = queue.popleft()
            if cur == end_idx:
                break
            for nb in map_obj._neighbors_of(coords[cur]):
                if nb not in parent and nb not in wall_idx_set:
                    parent[nb] = cur
                    queue.append(nb)

        if end_idx not in parent:
            return []

        # Reconstruct path
        path = []
        node = end_idx
        while node is not None:
            path.append(node)
            node = parent[node]
        path.reverse()
        return path

    def _show_dist_path(self, path: list, start_idx: int, end_idx: int):
        """Highlight the path and show the distance overlay in the bottom-left."""
        self._dist_path_indices = list(path)

        # Re-render base colors then overlay path
        self._refresh_hex_colors()
        if path:
            # Dim path (exclude start/end for special colors)
            mid = [i for i in path if i != start_idx and i != end_idx]
            if mid:
                self.setHexColors(self.distPathFill, mid)
            self.setHexColors(self.distStartFill, [start_idx])
            self.setHexColors(QColor(0, 220, 100, 180), [end_idx])  # green end

        hexes = len(path) - 1 if path else 0
        feet = hexes * 5
        mode_tag = " (straight)" if self._dist_mode_straight else ""
        if path:
            text = f"📏  {feet} ft  ({hexes} hexes){mode_tag}"
        else:
            text = "📏  No path"
        self._dist_label.setText(text)
        self._dist_label.adjustSize()
        self._position_dist_label()
        self._dist_label.setVisible(True)

    def _position_dist_label(self):
        """Place the distance label in the bottom-left of the view."""
        margin = 10
        lbl = self._dist_label
        x = margin
        y = self.height() - lbl.height() - margin
        lbl.move(x, y)

    def _refresh_hex_colors(self):
        """Reset all hexes and re-apply movement, zones, walls (with custom colors)."""
        self.setHexColors(self.defaultFill, list(range(len(self.hex_items))))
        if self.curMoveCoords:
            self.setHexColors(self.moveFill, self.curMoveCoords)
        for idxs in self._persistent_zones.values():
            self.setHexColors(self.persistFill, idxs)
        if self._wall_indices:
            # First paint all walls with default fill, then apply any custom colors
            self.setHexColors(self.wallFill, list(self._wall_indices))
            wall_hex_colors = getattr(self, '_wall_hex_colors', {})
            for idx, color in wall_hex_colors.items():
                if idx in self._wall_indices:
                    self.setHexColors(color, [idx])

    def show_prev_turn_path(self, from_idx: int, to_idx: int | None):
        """Highlight the actor's previous-turn movement path in purple."""
        self._refresh_hex_colors()
        if from_idx is not None and to_idx is not None and from_idx != to_idx:
            path = self._find_path(from_idx, to_idx)
            if path:
                mid = [i for i in path[1:-1]]
                if mid:
                    self.setHexColors(self.prevTurnPathFill, mid)
                self.setHexColors(QColor(140, 60, 220, 180), [from_idx])   # dark purple start
                self.setHexColors(QColor(180, 100, 255, 180), [to_idx])    # bright purple end
        elif from_idx is not None:
            # Actor didn't move — just highlight their hex
            self.setHexColors(QColor(140, 60, 220, 180), [from_idx])

    def clear_prev_turn_path(self):
        """Remove previous-turn path highlights."""
        self._refresh_hex_colors()

    def build_snap_tree(self, indexes):
        """
        Build a KD-Tree for snapping characters, using only the hexes
        passed in `indexes`. This allows snapping only to allowed hexes.
        """

        # Build list of (x, y) coordinates for *allowed* hexes
        snap_centers = [self.hex_centers_base[i] for i in indexes]

        if not snap_centers:
            self.snap_centers = []
            self.snap_tree = None
            return

        # Store filtered centers
        self.snap_centers = snap_centers

        # Build KD-Tree from filtered centers
        self.snap_tree = spatial.KDTree(self.snap_centers)

        #print("Snap KD-Tree built with", len(self.snap_centers), "hexes")
    
    def build_spell_tree(self, indexes):
        snap_centers = [self.hex_centers_base[i] for i in indexes]

        if not snap_centers:
            self.spell_centers = []
            self.spell_tree = None
            return

        self.spell_centers = snap_centers
        self.spell_index = indexes

        self.spell_tree = spatial.KDTree(self.spell_centers)

    def getSnapSpellIndex(self, scene_pos):
        if not self.spell_tree:
            return None

        map_offset = self.map_item.pos()
        local_x = scene_pos.x() - map_offset.x()
        local_y = scene_pos.y() - map_offset.y()

        dist, snap_idx = self.spell_tree.query((local_x, local_y))

        # Convert snap_idx → real index in hex grid
        
        return snap_idx
    
    def getSnapHexIndex(self, scene_pos):
        if not self.snap_tree:
            return None

        map_offset = self.map_item.pos()
        local_x = scene_pos.x() - map_offset.x()
        local_y = scene_pos.y() - map_offset.y()

        dist, snap_idx = self.snap_tree.query((local_x, local_y))

        # Convert snap_idx → real index in hex grid
        real_hex_index = self.curMoveCoords[snap_idx]
        return real_hex_index

    def show_character_popup(self, character_obj, scene_pos, prev_turn_callback=None, clear_callback=None):
        """
        Displays a styled info popup inside the graphics view near the clicked actor.
        prev_turn_callback: callable(actor) to show previous-turn path/log highlight.
        clear_callback: callable() to clear previous-turn highlights.
        """
        # Remove existing popup
        if self.info_popup:
            self.info_popup.deleteLater()
            self.info_popup = None

        c = character_obj
        hp = max(int(c.health), 0)
        max_hp = max(int(c.maxHealth), 1)
        hp_pct = hp / max_hp

        # Health bar colour: green → yellow → red
        if hp_pct > 0.5:
            bar_color = "#4caf50"
        elif hp_pct > 0.25:
            bar_color = "#ff9800"
        else:
            bar_color = "#f44336"

        bar_fill = max(int(hp_pct * 100), 0)

        # Collect active conditions
        conditions = []
        if getattr(c, 'shieldHP', 0):
            conditions.append(f'Mana Shield · {c.shieldHP} HP')
        if getattr(c, 'phaseName', None):
            conditions.append(c.phaseName)
        if getattr(c, 'altitude', 0):
            conditions.append(f'Altitude · {c.altitude} ft')
        if getattr(c, 'invoked', False):
            conditions.append('Invocation of Blood')
        # Persistent display conditions set by the engine (CC, Restrained, etc.)
        for cond in sorted(getattr(c, 'active_conditions', set())):
            conditions.append(f"⚡ {cond}")
        # Concentration (always live)
        if getattr(c, 'concentration_spell', None):
            ps = c.concentration_spell
            conditions.append(f"🔮 Concentrating: {ps.spell_name}")
        if hasattr(c, 'status') and c.status:
            for s in c.status:
                if s not in ('deathSaves', 'unconscious'):
                    conditions.append(f"• {s}")
                elif s == 'deathSaves':
                    conditions.append("💀 Death Saves")
                elif s == 'unconscious':
                    conditions.append("😵 Unconscious")

        actor_type = "Player" if getattr(c, 'is_player', False) else "Monster"
        type_color = "#66aaff" if getattr(c, 'is_player', False) else "#ff7777"

        # Build popup widget
        popup = QFrame(self)
        popup.setFixedWidth(320)
        popup.setStyleSheet(f"""
            QFrame#actorPopup {{
                background-color: #1e1e2e;
                border: 1px solid #444;
                border-radius: 8px;
            }}
            QLabel {{ background: transparent; color: #eee; }}
        """)
        popup.setObjectName("actorPopup")
        popup.setFrameShape(QFrame.NoFrame)

        outer = QVBoxLayout(popup)
        outer.setContentsMargins(10, 8, 10, 10)
        outer.setSpacing(6)

        # --- Header row: name + close button ---
        header_row = QHBoxLayout()
        header_row.setSpacing(4)

        name_lbl = QLabel(f"<b>{c.name}</b>")
        name_lbl.setStyleSheet("color: #ffffff; font-size: 20px;")
        header_row.addWidget(name_lbl, stretch=1)

        type_badge = QLabel(actor_type)
        type_badge.setStyleSheet(
            f"color: {type_color}; font-size: 16px; font-style: italic;"
        )
        type_badge.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        header_row.addWidget(type_badge)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(22, 22)
        close_btn.setStyleSheet("""
            QPushButton {
                background: transparent; color: #aaa;
                border: none; font-size: 16px;
            }
            QPushButton:hover { color: #fff; }
        """)
        close_btn.clicked.connect(self.hide_character_popup)
        header_row.addWidget(close_btn)
        outer.addLayout(header_row)

        # --- Divider ---
        div = QFrame()
        div.setFrameShape(QFrame.HLine)
        div.setStyleSheet("color: #444;")
        outer.addWidget(div)

        # --- HP bar ---
        hp_header = QHBoxLayout()
        hp_title = QLabel("HP")
        hp_title.setStyleSheet("color: #aaa; font-size: 16px;")
        hp_val = QLabel(f"{hp} / {max_hp}")
        hp_val.setStyleSheet("color: #eee; font-size: 16px;")
        hp_val.setAlignment(Qt.AlignRight)
        hp_header.addWidget(hp_title)
        hp_header.addWidget(hp_val)
        outer.addLayout(hp_header)

        bar_container = QFrame()
        bar_container.setFixedHeight(12)
        bar_container.setStyleSheet("""
            QFrame {
                background-color: #333;
                border-radius: 5px;
            }
        """)
        bar_inner_layout = QHBoxLayout(bar_container)
        bar_inner_layout.setContentsMargins(0, 0, 0, 0)
        bar_inner_layout.setSpacing(0)

        bar_fill_widget = QFrame()
        bar_fill_widget.setFixedHeight(12)
        bar_fill_widget.setStyleSheet(f"""
            QFrame {{
                background-color: {bar_color};
                border-radius: 5px;
            }}
        """)
        # Use a progress-bar-style proportional width via size policy + stretch
        bar_inner_layout.addWidget(bar_fill_widget, stretch=bar_fill)
        if bar_fill < 100:
            spacer = QFrame()
            spacer.setStyleSheet("background: transparent;")
            bar_inner_layout.addWidget(spacer, stretch=100 - bar_fill)

        outer.addWidget(bar_container)

        # --- Stats row ---
        stats_row = QHBoxLayout()
        for label, val in [("AC", c.ac), ("Speed", f"{c.speed} ft")]:
            stat_box = QVBoxLayout()
            stat_box.setSpacing(0)
            lbl = QLabel(label)
            lbl.setStyleSheet("color: #888; font-size: 14px;")
            lbl.setAlignment(Qt.AlignCenter)
            v = QLabel(str(val))
            v.setStyleSheet("color: #ddd; font-size: 18px; font-weight: bold;")
            v.setAlignment(Qt.AlignCenter)
            stat_box.addWidget(lbl)
            stat_box.addWidget(v)
            stats_row.addLayout(stat_box)
        outer.addLayout(stats_row)

        # --- Conditions ---
        if conditions:
            cond_div = QFrame()
            cond_div.setFrameShape(QFrame.HLine)
            cond_div.setStyleSheet("color: #444;")
            outer.addWidget(cond_div)
            for cond_text in conditions:
                cond_lbl = QLabel(cond_text)
                cond_lbl.setStyleSheet("color: #ffcc66; font-size: 15px;")
                outer.addWidget(cond_lbl)

        # --- Previous Turn button (shown only when turn data exists) ---
        if prev_turn_callback is not None:
            prev_div = QFrame()
            prev_div.setFrameShape(QFrame.HLine)
            prev_div.setStyleSheet("color: #444;")
            outer.addWidget(prev_div)

            prev_btn = QPushButton("Show Previous Turn")
            prev_btn.setCheckable(True)
            prev_btn.setStyleSheet("""
                QPushButton {
                    background: #2a2a3a; color: #c0a0ff; border: 1px solid #6040aa;
                    border-radius: 4px; padding: 4px 8px; font-size: 14px;
                }
                QPushButton:checked {
                    background: #4a2a7a; color: #ffffff; border: 2px solid #a060ff;
                }
                QPushButton:hover { background: #3a2a5a; }
            """)

            def _toggle_prev_turn(checked):
                if checked:
                    prev_turn_callback(character_obj)
                else:
                    if clear_callback:
                        clear_callback()

            prev_btn.toggled.connect(_toggle_prev_turn)
            outer.addWidget(prev_btn)

        # --- Set Stats button (always shown) ---
        stats_div = QFrame()
        stats_div.setFrameShape(QFrame.HLine)
        stats_div.setStyleSheet("color: #444;")
        outer.addWidget(stats_div)

        set_stats_btn = QPushButton("Set Stats")
        set_stats_btn.setStyleSheet("""
            QPushButton {
                background: #2a2a3a; color: #aaddff; border: 1px solid #446688;
                border-radius: 4px; padding: 4px 8px; font-size: 14px;
            }
            QPushButton:hover { background: #2a3a4a; }
        """)

        def _open_set_stats():
            dlg = SetStatsDialog(c, parent=self)
            if dlg.exec_() == SetStatsDialog.Accepted:
                dlg.apply()
                # Rebuild popup in same position to reflect new values
                popup.deleteLater()
                self.info_popup = None
                self.show_character_popup(c, scene_pos, prev_turn_callback, clear_callback)

        set_stats_btn.clicked.connect(_open_set_stats)
        outer.addWidget(set_stats_btn)

        popup.adjustSize()

        # Convert scene → view coords, clamp to stay inside the view
        view_pos = self.mapFromScene(scene_pos)
        x = min(view_pos.x() + 12, self.width() - popup.width() - 4)
        y = min(view_pos.y() + 12, self.height() - popup.height() - 4)
        popup.move(max(x, 0), max(y, 0))
        popup.show()
        popup.raise_()

        self.info_popup = popup

    def hide_character_popup(self):
        if self.info_popup:
            self.info_popup.deleteLater()
            self.info_popup = None
        # Always clear prev-turn highlights when popup is dismissed
        self.clear_prev_turn_path()

    def setMapPixmap(self, pixmap):
        if self.map_item is not None:
            self.scene.removeItem(self.map_item)
        self._auto_fit = True
        self._original_map_pixmap = pixmap          # keep full-res source
        self.map_item = self.scene.addPixmap(pixmap)
        self.map_item.setZValue(0)
        self.setSceneRect(self.map_item.sceneBoundingRect())
        self.map_item.setTransformationMode(Qt.SmoothTransformation)

    def addCharacterPixmap(self, pixmap, character):
        # add player object to character items to more easily move characters and retrieve character info
        character_item = self.scene.addPixmap(pixmap)
        self.character_objs.append(character)
        self.character_items.append(character_item)
        self._clean_pixmaps[character_item] = pixmap    # store original for centering
        self._original_pixmaps[character_item] = pixmap # store raw original (never overwritten)
        character_item.setZValue(2)
        character_item.setTransformationMode(Qt.SmoothTransformation)
        if len(self.hex_items) > 0:
            for hex in self.hex_items:
                hex.setZValue(1)
        
    def _outline_pen_for_zoom(self) -> 'QPen':
        """Return a zoom-aware black outline pen for hex grid items.

        Target: ~1.5 screen pixels wide regardless of zoom, capped at 1.0 scene unit.
        Below zoom ~0.4 the outline would be sub-pixel — return NoPen so Qt skips
        drawing it entirely (saves rendering work on large grids).
        """
        zoom = self.transform().m11()
        if zoom <= 0:
            return QPen(Qt.NoPen)
        width_scene = min(1.5 / zoom, 1.0)
        if width_scene * zoom < 0.4:        # would be <0.4px — invisible, skip rendering
            return QPen(Qt.NoPen)
        pen = QPen(QColor(0, 0, 0, 255))
        pen.setWidthF(width_scene)
        return pen

    def _refresh_hex_outlines(self):
        """Re-apply zoom-aware outline pen to every hex grid item.

        Skips the update if the zoom level hasn't changed enough to matter
        (avoids redundant setPen() calls on large grids during fast scrolling).
        """
        zoom = self.transform().m11()
        if abs(zoom - self._last_outline_zoom) < 0.001:
            return
        self._last_outline_zoom = zoom
        pen = self._outline_pen_for_zoom()
        for item in self.hex_items:
            item.setPen(pen)

    def fit_map(self):
        self._auto_fit = True
        rect = self.sceneRect()
        self.fitInView(rect, Qt.KeepAspectRatio)
        self.centerOn(rect.center())
        self._refresh_hex_outlines()

    def wheelEvent(self, event):
        self._auto_fit = False
        zoom_in_factor = 1.15
        zoom_out_factor = 1 / zoom_in_factor

        if event.angleDelta().y() > 0:
            zoom_factor = zoom_in_factor
        else:
            zoom_factor = zoom_out_factor

        self.scale(zoom_factor, zoom_factor)
        self._refresh_hex_outlines()
        event.accept()

    def _select_target_at(self, point):
        if self.spellAreaType == 'special':
            self.handleSpellAreaCheck(self.mapToScene(point))
            if self.affected:
                self.affectedSaved.emit(self.affected)
            return
        if self.spellAreaType == 'single':
            # Resolve clicks independently of hover events. A repeated click
            # may arrive without mouse movement between attacks.
            index = self._scene_pos_to_hex_idx(self.mapToScene(point))
            if index is not None and index in self.spell_index:
                self.affectedSaved.emit([index])
        elif self.affected is not None:
            self.affectedSaved.emit(self.affected)

    def mouseDoubleClickEvent(self, event):
        # Qt replaces the second press of a rapid pair with a double-click.
        if (event.button() == Qt.LeftButton and self.spellAreaCheck
                and self.spellAreaType == 'single' and not self._pre_encounter):
            self._select_target_at(event.pos())
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _paint_environment(self, event):
        if not self._pre_encounter or not self.terrain_brush:
            return False
        pos = self.mapToScene(event.pos())
        idx = self.getHexFromPoint(pos)
        if idx is None or not self.hex_items[idx].contains(self.hex_items[idx].mapFromScene(pos)):
            return True
        grid = self._map_obj_ref
        coord = grid._coord_list[idx]
        kind = self.terrain_brush
        erase = event.buttons() & Qt.RightButton or kind == 'Erase'
        if erase:
            for cells in grid.terrain.values():
                cells.discard(coord)
        else:
            for group in (environment.TILES[:4], environment.TILES[4:7]):
                if kind in group:
                    for other in group:
                        grid.terrain.get(other, set()).discard(coord)
            grid.terrain.setdefault(kind, set()).add(coord)
        self.setHexColors(self.wallFill if idx in self._wall_indices else self.defaultFill, [idx])
        return True

    def mousePressEvent(self, event):
        if event.button() in (Qt.LeftButton, Qt.RightButton) and self._paint_environment(event):
            return
        super().mousePressEvent(event)
        if event.button() == Qt.RightButton:
            scene_pos = self.mapToScene(event.pos())

            # Check if clicked a character icon
            clicked_item = self.itemAt(event.pos())

            # Wall edit mode: right-click opens edit dialog
            if self.wall_mode and self._wall_edit_mode:
                if self._selected_wall_indices:
                    self._show_wall_edit_dialog()
                return

            # Pre-encounter: right-click on multi-selected actor → Group popup
            if (self._pre_encounter
                    and clicked_item in self.character_items
                    and clicked_item in self._multi_selected_items):
                self._show_group_popup(scene_pos)
                return

            # Pre-encounter: right-click on empty space → start rubber-band selection
            if self._pre_encounter and clicked_item not in self.character_items:
                self._clear_multi_selection()
                self._rubber_band_start = event.pos()
                self._rubber_band_active = True
                return

            if clicked_item in self.character_items:
                index = self.character_items.index(clicked_item)
                character_obj = self.character_objs[index]

                # Show popup — pass prev-turn callbacks if available
                prev_cb = None
                if self._prev_turn_lookup is not None:
                    record = self._prev_turn_lookup(character_obj)
                    if record is not None:
                        def _make_prev_cb(rec):
                            def _cb(actor):
                                self.show_prev_turn_path(rec.get('from_idx'), rec.get('to_idx'))
                                if self._prev_turn_clear:
                                    # signal log highlight via clear callback reference holder
                                    pass
                                # Trigger log highlight via stored log-highlight callback
                                if hasattr(self, '_prev_turn_log_highlight'):
                                    self._prev_turn_log_highlight(rec)
                            return _cb
                        prev_cb = _make_prev_cb(record)

                self.show_character_popup(character_obj, scene_pos,
                                          prev_turn_callback=prev_cb,
                                          clear_callback=self._prev_turn_clear)
            else:
                # Clicked elsewhere → hide popup
                self.hide_character_popup()
                super().mousePressEvent(event)
                return
        if event.button() == Qt.LeftButton:
            self.last_mouse_pos = event.pos()
            item = self.itemAt(event.pos())
            self.selected_item = None

            # Distance-calc mode: two-click flow — accepts hex or actor clicks
            if self._dist_mode:
                idx = self._scene_pos_to_hex_idx(self.mapToScene(event.pos()))
                if idx is not None:
                    if self._dist_start_idx is None:
                        # First click — mark start
                        self._dist_start_idx = idx
                        self._refresh_hex_colors()
                        self.setHexColors(self.distStartFill, [idx])
                    else:
                        # Second click — compute and display path (pathing or straight-line)
                        if self._dist_mode_straight:
                            path = self._find_straight_line_path(self._dist_start_idx, idx)
                        else:
                            path = self._find_path(self._dist_start_idx, idx)
                        self._show_dist_path(path, self._dist_start_idx, idx)
                return

            # Wall-placement mode: apply according to selected Create/Delete mode
            if self.wall_mode and item in self.hex_items:
                idx = self.hex_items.index(item)
                if self._wall_edit_mode:
                    # Edit mode: left-click selects/deselects wall hexes
                    self._toggle_wall_selection(idx)
                    return
                if self._wall_drag_adding:
                    if idx not in self._wall_indices:
                        self._wall_indices.add(idx)
                        self.setHexColors(self.wallFill, [idx])
                        self.walls_changed.emit(set(self._wall_indices))
                else:
                    if idx in self._wall_indices:
                        self._wall_indices.discard(idx)
                        self.setHexColors(self.defaultFill, [idx])
                        self.walls_changed.emit(set(self._wall_indices))
                return

            # Fog-of-war mode: paint/erase fog on click
            if self.fog_mode:
                idx = self._scene_pos_to_hex_idx(self.mapToScene(event.pos()))
                if idx is not None:
                    cluster = self._fog_hex_cluster(idx)
                    changed = False
                    if self._fog_drag_adding:
                        for cidx in cluster:
                            if cidx not in self._fog_indices:
                                self._add_fog_hex(cidx)
                                changed = True
                    else:
                        for cidx in cluster:
                            if cidx in self._fog_indices:
                                self._remove_fog_hex(cidx)
                                changed = True
                    if changed:
                        self.fog_changed.emit(set(self._fog_indices))
                return

            if self.spellAreaCheck:
                self._select_target_at(event.pos())

            # ── Pre-encounter: single-actor drag or multi-group drag ──────────────
            if self._pre_encounter:
                if item in self.character_items:
                    if item in self._multi_selected_items:
                        # Begin moving the whole group
                        self._multi_drag_active = True
                        self._multi_drag_start_indices = {
                            it: self._scene_pos_to_hex_idx(
                                self._item_center_scene(it)
                            )
                            for it in self._multi_selected_items
                        }
                        self.selected_item = item
                        scene_pos = self.mapToScene(event.pos())
                        self._drag_clicked_hex = self._scene_pos_to_hex_idx(scene_pos)
                    else:
                        # Fresh single-actor click → clear any existing multi-selection
                        self._clear_multi_selection()
                        self.selected_item = item
                        scene_pos = self.mapToScene(event.pos())
                        self._drag_clicked_hex = self._scene_pos_to_hex_idx(scene_pos)
                elif item == self.map_item or item in self.hex_items or item is None:
                    # Clicked on empty space (no rubber-band on left-click — use right-click)
                    self._clear_multi_selection()
                    self.selected_item = self.map_item
                return  # handled

            if item == self.map_item:
                self.selected_item = item
                self._drag_clicked_hex = None
            elif item in self.character_items:
                self.selected_item = item
                # Record which grid hex was clicked so multi-hex actors snap correctly
                scene_pos = self.mapToScene(event.pos())
                clicked_idx = self._scene_pos_to_hex_idx(scene_pos)
                self._drag_clicked_hex = clicked_idx
            elif item in self.hex_items:  # Check if clicked item is a hexagon
                self.selected_item = item
                self._drag_clicked_hex = None

        super().mousePressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "_auto_fit", False):
            self.fit_map()
        if self._dist_label.isVisible():
            self._position_dist_label()
        if self._wall_toolbar.isVisible():
            self._position_wall_toolbar()
        if self._fog_toolbar.isVisible():
            self._position_fog_toolbar()
        if self._dist_toolbar.isVisible():
            self._position_dist_toolbar()

    def handleSpellAreaCheck(self, mouse_pos):
        if self.spellAreaType == 'special':
            from engine.special import area
            if self.affected:
                self.setHexColors(self.defaultFill, self.affected)
            grid = self.encounter.map
            aim = self.getHexFromPoint(mouse_pos)
            self.special_aim = grid._coord_list[aim] if aim is not None else None
            self.affected = area(self.curActor, grid, self.special_spec, aim)
            self.setHexColors(self.coneFill, self.affected)
        # need to pass hex distance and spell range through here
        # create self.spellrange and self.spellhexdistance?
        # cone and line assume its coming from char
        if self.spellAreaType == 'cone':
            affected = self.getConeHexes(distance_hexes=self.spellDistance, mouse_pos=mouse_pos)
            self.setHexColors(self.coneFill, affected)
        
        if self.spellAreaType == 'line':
            affected = self.getLineHexes(distance_hexes=self.spellDistance, mouse_pos=mouse_pos)
            self.setHexColors(self.coneFill, affected)
        
        # uses spell range
        if self.spellAreaType == 'square':
            affected = self.getSquareHexes(distance_hexes=self.spellDistance, mouse_pos=mouse_pos, spellRange = self.spellRange)
            self.setHexColors(self.coneFill, affected)
        
        if self.spellAreaType == 'sphere':
            affected = self.getSphereHexes(distance_hexes=self.spellDistance, mouse_pos=mouse_pos, spellRange=self.spellRange)
            self.setHexColors(self.coneFill, affected)
        
        if self.spellAreaType == 'single':
            affected = self.getSphereHexes(distance_hexes=self.spellDistance, mouse_pos=mouse_pos, spellRange=self.spellRange)
            self.setHexColors(self.coneFill, affected)

        # Notify the player view so it can show the targeting highlight through fog
        if self.affected is not None:
            self.target_area_changed.emit(set(self.affected))
        else:
            self.target_area_changed.emit(set())
        
        
        
        
        
        

    def mouseMoveEvent(self, event):
        if event.buttons() & (Qt.LeftButton | Qt.RightButton) and self._paint_environment(event):
            return
        
        if self.curActor != None:
            scene_pos = self.mapToScene(event.pos())
            if self.spellAreaCheck:
                self.handleSpellAreaCheck(scene_pos)

        # Wall drag-paint: paint/erase walls while LMB held (not in edit mode)
        if self.wall_mode and not self._wall_edit_mode and event.buttons() == Qt.LeftButton:
            item = self.itemAt(event.pos())
            if item in self.hex_items:
                idx = self.hex_items.index(item)
                if self._wall_drag_adding and idx not in self._wall_indices:
                    self._wall_indices.add(idx)
                    self.setHexColors(self.wallFill, [idx])
                    self.walls_changed.emit(set(self._wall_indices))
                elif not self._wall_drag_adding and idx in self._wall_indices:
                    self._wall_indices.discard(idx)
                    self.setHexColors(self.defaultFill, [idx])
                    self.walls_changed.emit(set(self._wall_indices))
            return

        # Fog drag-paint: paint/erase fog while LMB held
        if self.fog_mode and event.buttons() == Qt.LeftButton:
            idx = self._scene_pos_to_hex_idx(self.mapToScene(event.pos()))
            if idx is not None:
                cluster = self._fog_hex_cluster(idx)
                changed = False
                if self._fog_drag_adding:
                    for cidx in cluster:
                        if cidx not in self._fog_indices:
                            self._add_fog_hex(cidx)
                            changed = True
                else:
                    for cidx in cluster:
                        if cidx in self._fog_indices:
                            self._remove_fog_hex(cidx)
                            changed = True
                if changed:
                    self.fog_changed.emit(set(self._fog_indices))
            return

        # ── Rubber-band selection (right-button drag, pre-encounter only) ──────
        if event.buttons() == Qt.RightButton and self._rubber_band_active and self._rubber_band_start is not None:
            self._update_rubber_band(event.pos())
            return

        if event.buttons() == Qt.LeftButton and self.selected_item:
            # Convert view-space delta into scene-space delta
            old_pos_scene = self.mapToScene(self.last_mouse_pos)
            new_pos_scene = self.mapToScene(event.pos())
            delta_scene = new_pos_scene - old_pos_scene
            if self.curActor != None:
                turnCharacterItem = self.character_items[self.character_objs.index(self.curActor)]
            else:
                turnCharacterItem = None

            if self.selected_item == self.map_item or self.selected_item in self.hex_items:
                self.map_item.setPos(self.map_item.pos() + delta_scene)
                for item in self.character_items:
                    item.setPos(item.pos() + delta_scene)
                for hex_item in self.hex_items:
                    hex_item.setPos(hex_item.pos() + delta_scene)

            # Pre-encounter: single actor drag or multi-group drag
            elif self._pre_encounter and self.selected_item in self.character_items:
                if self.hex_tree is not None:
                    scene_pos = self.mapToScene(event.pos())
                    real_hex_index = self._scene_pos_to_hex_idx(scene_pos)
                    if real_hex_index is not None:
                        if self._multi_drag_active and self._multi_drag_start_indices:
                            # Move all selected actors, keeping relative hex offsets
                            anchor_item = self.selected_item
                            anchor_start = self._multi_drag_start_indices.get(anchor_item)
                            if anchor_start is not None:
                                delta_idx = real_hex_index  # dest hex for the dragged actor
                                self._snap_item_to_hex(anchor_item, delta_idx)
                                self._pre_enc_last_snap_idx = delta_idx
                                # Move other items visually to keep formation
                                map_offset = self.map_item.pos()
                                for it in self._multi_selected_items:
                                    if it is anchor_item:
                                        continue
                                    other_start = self._multi_drag_start_indices.get(it)
                                    if other_start is None:
                                        continue
                                    ax, ay = self.hex_centers_base[anchor_start]
                                    ox, oy = self.hex_centers_base[other_start]
                                    dx, dy = ox - ax, oy - ay
                                    dest_cx, dest_cy = self.hex_centers_base[delta_idx]
                                    target_cx = dest_cx + dx + map_offset.x()
                                    target_cy = dest_cy + dy + map_offset.y()
                                    item_scale = it.scale() if it.scale() != 0 else 1.0
                                    clean = self._clean_pixmaps.get(it)
                                    icon_w = (clean.width() * item_scale) if clean else it.boundingRect().width()
                                    icon_h = (clean.height() * item_scale) if clean else it.boundingRect().height()
                                    it.setPos(target_cx - icon_w / 2, target_cy - icon_h / 2)
                        else:
                            # Single-actor drag
                            actor = self.character_objs[self.character_items.index(self.selected_item)]
                            map_offset = self.map_item.pos()
                            from engine.size_utils import hex_count, get_size_cat, compute_footprint
                            is_multihex = actor is not None and hex_count(actor) > 1
                            if is_multihex and self._map_obj_ref is not None:
                                coords = list(self._map_obj_ref.arrayCenters)
                                if real_hex_index < len(coords):
                                    anchor_coord = coords[real_hex_index]
                                    size_cat = get_size_cat(actor)
                                    fp_coords = compute_footprint(anchor_coord, size_cat, self._map_obj_ref)
                                    fp_indices = [self._map_obj_ref.convertToViewerCoords(c) for c in fp_coords]
                                    fp_positions = [
                                        (self.hex_centers_base[i][0] + map_offset.x(),
                                         self.hex_centers_base[i][1] + map_offset.y())
                                        for i in fp_indices if i < len(self.hex_centers_base)
                                    ]
                                    fp_px, pos_x, pos_y = self._build_footprint_pixmap(actor, fp_positions)
                                    if fp_px is not None:
                                        self._clean_pixmaps[self.selected_item] = fp_px
                                        self.selected_item.setPixmap(fp_px)
                                        self.selected_item.setPos(pos_x, pos_y)
                            else:
                                self._snap_item_to_hex(self.selected_item, real_hex_index)
                            self._pre_enc_last_snap_idx = real_hex_index
            elif self.selected_item == turnCharacterItem:

                if self.snap_tree is not None:
                    scene_pos = self.mapToScene(event.pos())
                    real_hex_index = self.getSnapHexIndex(scene_pos)

                    if real_hex_index is not None:
                        # For multi-hex actors: snap the specific hex that was clicked,
                        # not the icon center. This keeps the footprint aligned to the grid.
                        actor = self.curActor
                        map_offset = self.map_item.pos()
                        snap_center_local = self.hex_centers_base[real_hex_index]
                        snap_hex_scene = (
                            snap_center_local[0] + map_offset.x(),
                            snap_center_local[1] + map_offset.y()
                        )

                        # Check if this is a multi-hex actor with a known clicked hex
                        from engine.size_utils import hex_count, get_actor_anchor
                        is_multihex = actor is not None and hex_count(actor) > 1
                        clicked_hex = self._drag_clicked_hex

                        if is_multihex and clicked_hex is not None and self.map_item.scene() is not None:
                            # Compute offset: where was the clicked hex relative to the pixmap top-left
                            clicked_local = self.hex_centers_base[clicked_hex]
                            clicked_scene = (
                                clicked_local[0] + map_offset.x(),
                                clicked_local[1] + map_offset.y()
                            )
                            # Rebuild the footprint centered on the new anchor hex
                            # Anchor hex = real_hex_index; recompute fp_indices from map
                            from engine.size_utils import get_size_cat, compute_footprint
                            import numpy as np
                            map_obj = None
                            # Find the map object via character_objs/encounter link
                            if hasattr(self, '_map_obj_ref') and self._map_obj_ref is not None:
                                map_obj = self._map_obj_ref
                            if map_obj is not None:
                                coords = list(map_obj.arrayCenters)
                                if real_hex_index < len(coords):
                                    anchor_coord = coords[real_hex_index]
                                    size_cat = get_size_cat(actor)
                                    from engine.size_utils import can_place_footprint
                                    fp_coords = compute_footprint(anchor_coord, size_cat, map_obj)
                                    fp_indices = [map_obj.convertToViewerCoords(c) for c in fp_coords]
                                    fp_positions = [
                                        (self.hex_centers_base[i][0] + map_offset.x(),
                                         self.hex_centers_base[i][1] + map_offset.y())
                                        for i in fp_indices if i < len(self.hex_centers_base)
                                    ]
                                    fp_px, pos_x, pos_y = self._build_footprint_pixmap(actor, fp_positions)
                                    if fp_px is not None:
                                        self._clean_pixmaps[self.selected_item] = fp_px
                                        self.selected_item.setPixmap(fp_px)
                                        self.selected_item.setPos(pos_x, pos_y)
                                    return
                            # Fallback: no map ref — just center on snapped hex
                            clean = self._clean_pixmaps.get(self.selected_item)
                            icon_w = clean.width() if clean else self.selected_item.boundingRect().width()
                            icon_h = clean.height() if clean else self.selected_item.boundingRect().height()
                            self.selected_item.setPos(snap_hex_scene[0] - icon_w / 2, snap_hex_scene[1] - icon_h / 2)
                        else:
                            # Single-hex actor: snap icon center to hex center
                            clean = self._clean_pixmaps.get(self.selected_item)
                            item_scale = self.selected_item.scale() if self.selected_item.scale() != 0 else 1.0
                            if clean is not None:
                                icon_w = clean.width() * item_scale
                                icon_h = clean.height() * item_scale
                            else:
                                icon_w = self.selected_item.boundingRect().width() * item_scale
                                icon_h = self.selected_item.boundingRect().height() * item_scale
                            snap_x = snap_hex_scene[0] - icon_w / 2
                            snap_y = snap_hex_scene[1] - icon_h / 2
                            if self.selected_item in self._clean_pixmaps:
                                actual_w = self.selected_item.boundingRect().width()
                                if actual_w > (icon_w / item_scale if item_scale != 0 else icon_w):
                                    snap_x -= _OUTLINE_THICKNESS * item_scale
                                    snap_y -= _OUTLINE_THICKNESS * item_scale
                            self.selected_item.setPos(snap_x, snap_y)
                else:
                    self.selected_item.setPos(self.selected_item.pos() + delta_scene)

        self.last_mouse_pos = event.pos()
    
    def _build_footprint_pixmap(self, actor, fp_positions_scene):
        """
        Build a pixmap where each footprint hex is drawn as a filled hexagon
        textured with the actor's image. Returns (pixmap, pos_x, pos_y) where
        (pos_x, pos_y) is the scene-space top-left corner to pass to setPos().
        """
        from PyQt5.QtGui import QPolygonF

        r = getattr(self, 'radius', 30)
        a = math.pi / 3  # 60° — flat-top hex

        # Find actor's pixmap item to get the source image
        try:
            idx = self.character_objs.index(actor)
            pitem = self.character_items[idx]
        except ValueError:
            return None, 0, 0

        orig = self._original_pixmaps.get(pitem)
        if orig is None:
            orig = self._clean_pixmaps.get(pitem)
        if orig is None:
            orig = pitem.pixmap()

        xs = [p[0] for p in fp_positions_scene]
        ys = [p[1] for p in fp_positions_scene]
        min_x = min(xs) - r
        min_y = min(ys) - r
        max_x = max(xs) + r
        max_y = max(ys) + r
        w = int(max_x - min_x) + 2
        h = int(max_y - min_y) + 2

        # Scale actor image to cover the whole footprint bounding box
        scaled_img = orig.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        # Center the (potentially over-expanded) image
        img_ox = (scaled_img.width() - w) // 2
        img_oy = (scaled_img.height() - h) // 2

        px = QPixmap(w, h)
        px.fill(Qt.transparent)
        painter = QPainter(px)
        painter.setRenderHint(QPainter.Antialiasing)

        hex_fill = QColor(200, 200, 200, 80)  # light grey tint between hexes
        border_pen = QPen(QColor(40, 40, 40, 220), 2)

        for cx, cy in fp_positions_scene:
            lx = cx - min_x
            ly = cy - min_y
            pts = [
                QPointF(lx + r * math.cos(a * i), ly + r * math.sin(a * i))
                for i in range(6)
            ]
            poly = QPolygonF(pts)
            path = QPainterPath()
            path.addPolygon(poly)
            path.closeSubpath()

            # Fill with actor image clipped to hex
            painter.save()
            painter.setClipPath(path)
            painter.drawPixmap(-img_ox, -img_oy, scaled_img)
            painter.restore()

            # Draw hex border
            painter.setPen(border_pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawPolygon(poly)

        painter.end()
        return px, min_x, min_y

    def moveActor(self, actor, newIndex, fp_indices=None):
        index = self.character_objs.index(actor)
        pixmap = self.character_items[index]

        item = self.map_item
        delta_x, delta_y = item.pos().x(), item.pos().y()

        hexCenters = [[x.x(), x.y()] for x in self.arrayCenters]
        hexArrays = np.array(hexCenters) + np.array([delta_x, delta_y])

        is_multihex = fp_indices and len(fp_indices) > 1

        if is_multihex:
            fp_positions = [(hexArrays[i][0], hexArrays[i][1]) for i in fp_indices]
            fp_px, pos_x, pos_y = self._build_footprint_pixmap(actor, fp_positions)
            if fp_px is not None:
                self._clean_pixmaps[pixmap] = fp_px
                pixmap.setPixmap(fp_px)
                pixmap.setScale(1.0)    # footprint pixmap is already in scene units
                pixmap.setPos(pos_x, pos_y)
        else:
            snap_coord = hexArrays[newIndex]
            item_scale = pixmap.scale() if pixmap.scale() != 0 else 1.0

            # Use the clean (no-outline) pixmap size for accurate centering
            clean = self._clean_pixmaps.get(pixmap)
            if clean is not None:
                icon_w = clean.width() * item_scale
                icon_h = clean.height() * item_scale
            else:
                icon_w = pixmap.boundingRect().width() * item_scale
                icon_h = pixmap.boundingRect().height() * item_scale

            snap_x = snap_coord[0] - icon_w / 2
            snap_y = snap_coord[1] - icon_h / 2

            # Compensate if outline is currently applied (outline added in stored-pixel space)
            actual_w = pixmap.boundingRect().width()
            if clean is not None and actual_w > clean.width():
                snap_x -= _OUTLINE_THICKNESS * item_scale
                snap_y -= _OUTLINE_THICKNESS * item_scale

            pixmap.setPos(snap_x, snap_y)

    def getCurActorHexIndex(self):
        """
        Returns the hex index (in self.arrayCenters) of the hex where
        the current active actor is standing.

        Uses the actor's scene position and the hex KD-tree.
        """

        # Must have an active actor selected
        if self.curActor is None:
            return None

        # Character's scene position (center point)
        charIndex = self.character_objs.index(self.curActor)
        char_item = self.character_items[charIndex]
        char_rect = char_item.boundingRect()
        char_center = char_item.mapToScene(char_rect.center())

        # Convert scene position → map-local position
        map_offset = self.map_item.pos()
        local_x = char_center.x() - map_offset.x()
        local_y = char_center.y() - map_offset.y()

        # Query the full hex grid KD-tree
        if self.hex_tree is None:
            return None

        dist, hex_index = self.hex_tree.query((local_x, local_y))

        return hex_index

        
    def mouseReleaseEvent(self, event):
        if self.terrain_brush and event.button() in (Qt.LeftButton, Qt.RightButton):
            return
        # ── Rubber-band: finalize selection on right-button release ─────────
        if event.button() == Qt.RightButton and self._rubber_band_active:
            self._finish_rubber_band()
            return

        if event.button() == Qt.LeftButton:
            if self._multi_drag_active and self._pre_encounter and self._map_obj_ref is not None:
                anchor_item = self.selected_item
                if (anchor_item in self.character_items
                        and self._pre_enc_last_snap_idx is not None):
                    anchor_actor = self.character_objs[self.character_items.index(anchor_item)]
                    anchor_start = self._multi_drag_start_indices.get(anchor_item)
                    anchor_dest  = self._pre_enc_last_snap_idx
                    coords = list(self._map_obj_ref.arrayCenters)
                    if anchor_dest < len(coords):
                        self._map_obj_ref.repositionActor(anchor_actor, coords[anchor_dest])
                    # Commit other actors at their relative offset destinations
                    for it in self._multi_selected_items:
                        if it is anchor_item:
                            continue
                        other_start = self._multi_drag_start_indices.get(it)
                        if other_start is None or anchor_start is None:
                            continue
                        ax, ay = self.hex_centers_base[anchor_start]
                        ox, oy = self.hex_centers_base[other_start]
                        # Find the hex nearest to the visual position of this item
                        snap_idx = self._scene_pos_to_hex_idx(
                            self._item_center_scene(it)
                        )
                        if snap_idx is not None and snap_idx < len(coords):
                            other_actor = self.character_objs[self.character_items.index(it)]
                            self._map_obj_ref.repositionActor(other_actor, coords[snap_idx])
                self.loadFromEncounter(self.encounter)
                self._multi_drag_active = False
                self._multi_drag_start_indices = {}
                self.selected_item = None
                self._pre_enc_last_snap_idx = None
                return

            # ── Single-actor pre-encounter drop ─────────────────────────────────
            if (self._pre_encounter
                    and self.selected_item in self.character_items
                    and self._pre_enc_last_snap_idx is not None
                    and self._map_obj_ref is not None):
                actor_idx = self.character_items.index(self.selected_item)
                actor = self.character_objs[actor_idx]
                coords = list(self._map_obj_ref.arrayCenters)
                if self._pre_enc_last_snap_idx < len(coords):
                    dest_coord = coords[self._pre_enc_last_snap_idx]
                    self._map_obj_ref.repositionActor(actor, dest_coord)
                    self.loadFromEncounter(self.encounter)
            self.selected_item = None
            self._pre_enc_last_snap_idx = None

    def getHexFromPoint(self, scene_pos):
        if not self.hex_tree:
            return None

        map_offset = self.map_item.pos()
        local_x = scene_pos.x() - map_offset.x()
        local_y = scene_pos.y() - map_offset.y()

        dist, snap_idx = self.hex_tree.query((local_x, local_y))

        
        return snap_idx

    def angleDiff(self, a, b):
        """Return smallest angular difference (kept for backward compat)."""
        import math
        diff = abs(a - b) % (2 * math.pi)
        if diff > math.pi:
            diff = 2 * math.pi - diff
        return diff

    @lru_cache(maxsize=2048)
    def calcLine(self, index1, index2, hexLimit):
        return hex_calc_line(index1, index2, hexLimit, self.encounter.map)

    @lru_cache(maxsize=2048)
    def calcHexes(self, index1, index2, hexLimit):
        return hex_calc_hexes(index1, index2, hexLimit, self.encounter.map)

    def calcSquare(self, index1, index2, hexLimit):
        return hex_calc_square(index1, index2, hexLimit, self.encounter.map)
    def getSphereHexes(self, distance_hexes, spellRange, mouse_pos):
        
        if self.affected != None:
            self.setHexColors(self.defaultFill, self.affected)
            self.setCurMoveCoords(self.curMoveCoords)
            self.affected = None

        actor_hex = self.getCurActorHexIndex()
        if actor_hex is None or actor_hex < 0:
            return []
        

        # calc snap coords this section should be moved to combo box change (calc spell hexes once not on each mouse move)
        
        spellSnapInd = self.getSnapSpellIndex(mouse_pos)
        target_hex = self.spell_index[spellSnapInd]
        #print(target_hex)
        if target_hex is None:
            return []
        map = self.encounter.map
        affected = [ind for ind in range(len(self.hex_centers_base ))
                    if map.distanceCalc(target_hex, ind) <= distance_hexes]

        self.affected = affected
        
        return affected
    
    def calcSpellLimit(self, spellRange):
        actor_hex = self.getCurActorHexIndex()
        grid = self.encounter.map
        hexInRange = [i for i in range(len(grid.arrayCenters))
                      if grid.distanceCalc(actor_hex, i) <= spellRange]
        self.build_spell_tree(hexInRange)
    def getLineHexes(self, distance_hexes, mouse_pos):
        
        if self.affected != None:
            self.setHexColors(self.defaultFill, self.affected)
            self.setCurMoveCoords(self.curMoveCoords)
            self.affected = None
        # Validate actor
        actor_hex = self.getCurActorHexIndex()
        if actor_hex is None or actor_hex < 0:
            return []

        ax, ay = self.hex_centers_base[actor_hex]

        # Identify which hex mouse is pointing at
        target_hex = self.getHexFromPoint(mouse_pos)
        if target_hex is None:
            return []
        affected = self.calcLine(actor_hex, target_hex, distance_hexes)
        self.affected = affected
        return affected


    def getSquareHexes(self, distance_hexes, mouse_pos, spellRange):
        if self.affected != None:
            self.setHexColors(self.defaultFill, self.affected)
            self.setCurMoveCoords(self.curMoveCoords)
            self.affected = None
        # Validate actor
        actor_hex = self.getCurActorHexIndex()
        if actor_hex is None or actor_hex < 0:
            return []

        ax, ay = self.hex_centers_base[actor_hex]

        # Identify which hex mouse is pointing at
        spellSnapInd = self.getSnapSpellIndex(mouse_pos)
        target_hex = self.spell_index[spellSnapInd]
        if target_hex is None:
            return []
        affected = self.calcSquare(actor_hex, target_hex, distance_hexes)
        self.affected = affected
        return affected

    def getConeHexes(self, distance_hexes, mouse_pos):
        """
        Returns a list of hex indices affected by a cone originating from
        the current actor, snapped to nearest hex direction.

        No drawing or highlighting — just logic.
        """
        
        if self.affected != None:
            self.setHexColors(self.defaultFill, self.affected)
            self.setCurMoveCoords(self.curMoveCoords)
            self.affected = None
        # Validate actor
        actor_hex = self.getCurActorHexIndex()
        if actor_hex is None or actor_hex < 0:
            return []

        ax, ay = self.hex_centers_base[actor_hex]

        # Identify which hex mouse is pointing at
        target_hex = self.getHexFromPoint(mouse_pos)
        if target_hex is None:
            return []
        affected = self.calcHexes(actor_hex, target_hex, distance_hexes)
        self.affected = affected
        return affected
       


    def drawHexGrid(self, heightNumber, map_rect):
        if heightNumber == 0:
            self.arrayCenters.clear()
            self.clearGrid()
            return
        
        height = map_rect.height()
        width = map_rect.width()
        map_item_pos = self.map_item.pos()
        top_left_x = map_item_pos.x()
        top_left_y = map_item_pos.y()
        
        startingPoint = [top_left_x, top_left_y]
        r = height / (2 * (1 + (heightNumber - 1) * 2 * math.cos(math.pi * 60 / 180)))
        self.radius = r
        a = 2 * math.pi / 6
        x, y = startingPoint
        x = x + r 
        y += r * math.sin(a)
        self.arrayCenters.clear()
        self.clearGrid()
        

        while y + r * math.sin(a) <= height + 2 * startingPoint[1] :
            previousY = y
            previousX = x
            j = 0
            while x + r * (1 + math.cos(a)) <= width + startingPoint[0] + r :
                center = QPointF(x, y)
                self.arrayCenters.append(center)

                # Draw hexagon at center
                hex_points = []
                for i in range(6):
                    angle_rad = a * i
                    x_i = x + r * math.cos(angle_rad)
                    y_i = y + r * math.sin(angle_rad)
                    hex_points.append(QPointF(x_i, y_i))

                hex_polygon = QGraphicsPolygonItem()
                hex_polygon.setPolygon(QPolygonF(hex_points))
                hex_polygon.setPen(self._outline_pen_for_zoom())
                self.scene.addItem(hex_polygon)
                self.hex_items.append(hex_polygon)  # Store hexagon in hex_items

                x += r * (1 + math.cos(a))
                y += (-1) ** j * r * math.sin(a)
                j += 1

            x = previousX
            y = previousY
            y += 2 * r * math.sin(a)

        if heightNumber > 0:
            self.hex_size = QSizeF(4*r * (1+ math.cos(a))/3, 2*r * math.sin(a))  # Adjust size as needed
            self.hex_path = self.createHexagonPath(self.hex_size.toSize())
            self.setCharsToHexes()
        
        self.hex_centers_base = [(c.x(), c.y()) for c in self.arrayCenters]
        self.hex_tree = spatial.KDTree(self.hex_centers_base)

        # The staggered last row can extend past the art. Include those
        # legacy cells in Fit map so that edge tokens stay reachable.
        self.setSceneRect(self.map_item.sceneBoundingRect().adjusted(-r, -r, r, r))
        self.setHexColors(self.defaultFill, range(len(self.hex_items)))

        # Restore fog overlays on the new hex grid
        self._reapply_fog()

    def setCharsToHexes(self):
        # Determine storage resolution: at least _ICON_RENDER_PX so icons stay
        # sharp when the user zooms in, even on large maps with tiny hex cells.
        hex_max = max(int(self.hex_size.width()), int(self.hex_size.height()))
        if hex_max < _ICON_RENDER_PX:
            up = _ICON_RENDER_PX / hex_max
            store_w = max(int(self.hex_size.width() * up), 1)
            store_h = max(int(self.hex_size.height() * up), 1)
            icon_scale = 1.0 / up            # item.setScale → visual size = hex_size
        else:
            store_w = int(self.hex_size.width())
            store_h = int(self.hex_size.height())
            icon_scale = 1.0

        store_size = QSize(store_w, store_h)
        hex_path_store = self.createHexagonPath(store_size)

        for character_item in self.character_items:
            # Always use the raw original so we don't clip a multi-hex scaled icon
            source_pixmap = self._original_pixmaps.get(
                character_item,
                self._clean_pixmaps.get(character_item, character_item.pixmap())
            )

            # Scale the source image to fill the storage resolution
            character_pixmap = source_pixmap.scaled(
                store_size, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )

            # Clip the image to the hexagon outline at storage resolution
            clip_path = QPainterPath()
            clip_path.addRect(QRectF(QPointF(), QSizeF(store_size)))
            clip_path = clip_path.intersected(hex_path_store)

            combined_pixmap = QPixmap(store_size)
            combined_pixmap.fill(Qt.transparent)
            painter = QPainter(combined_pixmap)
            painter.setClipPath(clip_path)
            painter.drawPixmap(combined_pixmap.rect(), character_pixmap)
            painter.end()

            # Store clean clipped pixmap BEFORE any outline, then apply scale
            self._clean_pixmaps[character_item] = combined_pixmap
            character_item.setPixmap(combined_pixmap)
            character_item.setScale(icon_scale)
    
    TERRAIN_COLORS = {
        'Running water': '#178ce5', 'Difficult ground': '#cb8335', 'Climb': '#93653d',
        'Loose earth': '#655146', 'Shade': '#7166ad', 'Sunlight': '#ffd34b',
        'Darkness': '#19152e', 'Smoke': '#8d999f', 'Silence': '#c250b0',
    }

    def setHexColors(self, fill_color, indexes):
        brush = QBrush(fill_color)
        pen = self._outline_pen_for_zoom()
        for ind in indexes:
            hex_polygon = self.hex_items[ind]
            grid = getattr(self, '_map_obj_ref', None)
            paint = brush
            if grid is not None and ind < len(grid._coord_list):
                coord = grid._coord_list[ind]
                names = [k for k, cells in getattr(grid, 'terrain', {}).items() if coord in cells]
                hex_polygon.setToolTip(' · '.join(names))
                if names and fill_color in (self.defaultFill, self.moveFill):
                    color = QColor(self.TERRAIN_COLORS[names[-1]])
                    color.setAlpha(155 if fill_color == self.moveFill else 100)
                    paint = QBrush(color)
            hex_polygon.setBrush(paint)
            hex_polygon.setPen(pen)

    def createHexagonPath(self, size):
        path = QPainterPath()
        path.moveTo(size.width() / 4, 0)
        path.lineTo(3 * size.width() / 4, 0)
        path.lineTo(size.width(), size.height() / 2)
        path.lineTo(3 * size.width() / 4, size.height())
        path.lineTo(size.width() / 4, size.height())
        path.lineTo(0, size.height() / 2)
        path.closeSubpath()
        return path
   

    def clearGrid(self):
        # Remove fog overlays — they're children of hex items so they go with them,
        # but we clear the lookup dict so _reapply_fog can recreate them after redraw
        self._fog_dm_items.clear()
        # Remove only hex grid items
        for item in self.hex_items:
            self.scene.removeItem(item)
        self.hex_items.clear()

    def addRedOutline(self, pixmap, thickness=3):
        """
        Returns a new QPixmap with a red outline drawn around it.
        :param pixmap: QPixmap to outline
        :param thickness: outline width in pixels
        """
        # Create a new pixmap big enough for outline
        outlined = QPixmap(pixmap.width() + thickness*2, pixmap.height() + thickness*2)
        outlined.fill(Qt.transparent)

        painter = QPainter(outlined)
        painter.setRenderHint(QPainter.Antialiasing)

        # Draw original pixmap
        painter.drawPixmap(thickness, thickness, pixmap)

        # Red outline
        pen = QPen(Qt.red)
        pen.setWidth(thickness)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)

        # Outline rectangle
        painter.drawRect(
            thickness // 2,
            thickness // 2,
            pixmap.width() + thickness,
            pixmap.height() + thickness
        )

        painter.end()

        return outlined

    def remove_red_outline(self, pixmap):
        """
        Removes the red outline previously drawn around the pixmap.
        Crops by _OUTLINE_THICKNESS pixels on each side.
        """
        if pixmap.isNull():
            return pixmap

        outline = _OUTLINE_THICKNESS
        cropped = pixmap.copy(
            outline,
            outline,
            pixmap.width() - outline * 2,
            pixmap.height() - outline * 2
        )
        return cropped

    def removeAllActors(self):
        for item in self.character_items:
            self.scene.removeItem(item)
        
        self.character_items.clear()
        self.character_objs.clear()
        self._clean_pixmaps.clear()
        self._original_pixmaps.clear()

    def loadFromEncounter(self, myEncounter):
        
        self.removeAllActors()
        for player in myEncounter.totalList:
            if player not in myEncounter.sortedInitList and not (getattr(player, 'objectSpec', None) and player.alive):
                continue  # Removed combatants remain in totalList for the damage summary.
            px = _get_actor_pixmap(player)
            self.addCharacterPixmap(px, player)
        
        # resize them to single-hex (base size before multi-hex scaling)
        self.setCharsToHexes()

        # set curActor
        self.curActor = (list(myEncounter.sortedInitList)[myEncounter.curTurn]
                         if myEncounter.sortedInitList else None)

        # Move each actor to their position, passing full footprint for multi-hex actors
        map_obj = myEncounter.map
        seen_actors: set = set()
        for coord, occupant in map_obj.arrayCenters.items():
            if occupant == '' or id(occupant) in seen_actors:
                continue
            seen_actors.add(id(occupant))

            anchor_coord = getattr(occupant, '_anchor_coord', None) or coord
            anchor_idx = map_obj.convertToViewerCoords(anchor_coord)

            # Collect all footprint coords for this actor
            footprint_coords = [c for c, v in map_obj.arrayCenters.items() if v is occupant]
            fp_indices = [map_obj.convertToViewerCoords(c) for c in footprint_coords]

            self.moveActor(occupant, anchor_idx, fp_indices if len(fp_indices) > 1 else None)




class GroupedComboBox(QComboBox):
    """
    A QComboBox that supports non-selectable section headers,
    useful for grouping items such as spell levels.
    """

    def __init__(self, parent=None):
        super().__init__(parent)

        # Use a standard item model so we can mark headers as unselectable
        self.model = QStandardItemModel()
        self.setModel(self.model)

    def addHeader(self, text):
        """
        Add a non-selectable header row.
        """
        item = QStandardItem(text)

        # Make header visually distinct
        font = QFont()
        font.setBold(True)
        item.setFont(font)
        item.setFlags(Qt.NoItemFlags)     # Not selectable
        item.setData(True, Qt.UserRole+1) # custom flag marking this as a header

        self.model.appendRow(item)

    def addItemToGroup(self, text, data=None):
        """
        Add a normal selectable item.
        """
        item = QStandardItem(text)
        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)

        if data is not None:
            item.setData(data, Qt.UserRole)

        self.model.appendRow(item)

    def isHeader(self, index):
        """
        Optional helper to check if a model row is a header.
        """
        item = self.model.item(index)
        if item:
            return bool(item.data(Qt.UserRole+1))
        return False

    def clear(self):
        """Override to reliably clear the custom model."""
        self.model.clear()
        super().clear()


# ── Party Health Widget ──────────────────────────────────────────────────────

class PartyHealthCard(QFrame):
    """
    A single row showing one actor's icon, name, health bar, and HP numbers.
    Styled to match the dark popup aesthetic.
    """
    def __init__(self, actor, parent=None):
        super().__init__(parent)
        self.actor = actor
        self.setObjectName("partyHealthCard")
        self.setStyleSheet("""
            QFrame#partyHealthCard {
                background: #1e1e2e;
                border: 1px solid #2a2a44;
                border-radius: 5px;
            }
        """)

        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 8, 4)
        row.setSpacing(8)

        # Icon
        self._icon_lbl = QLabel()
        self._icon_lbl.setFixedSize(36, 36)
        self._icon_lbl.setScaledContents(True)
        px = _get_actor_pixmap(actor)
        self._icon_lbl.setPixmap(px.scaled(36, 36, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        row.addWidget(self._icon_lbl)

        # Name + bar column
        mid = QVBoxLayout()
        mid.setSpacing(2)
        mid.setContentsMargins(0, 0, 0, 0)

        self._name_lbl = QLabel(actor.name)
        self._name_lbl.setStyleSheet("color: #ddd; font-size: 13px; font-weight: bold; background: transparent;")
        mid.addWidget(self._name_lbl)

        # Health bar (QFrame with fill child — same pattern as popup)
        bar_bg = QFrame()
        bar_bg.setFixedHeight(8)
        bar_bg.setStyleSheet("QFrame { background: #333; border-radius: 4px; }")
        bar_inner = QHBoxLayout(bar_bg)
        bar_inner.setContentsMargins(0, 0, 0, 0)
        bar_inner.setSpacing(0)
        self._bar_fill = QFrame()
        self._bar_fill.setFixedHeight(8)
        self._bar_spacer = QFrame()
        self._bar_spacer.setStyleSheet("background: transparent;")
        bar_inner.addWidget(self._bar_fill)
        bar_inner.addWidget(self._bar_spacer)
        self._bar_bg = bar_bg
        mid.addWidget(bar_bg)

        row.addLayout(mid, stretch=1)

        # HP numbers
        self._hp_lbl = QLabel()
        self._hp_lbl.setStyleSheet("color: #aaa; font-size: 12px; background: transparent;")
        self._hp_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._hp_lbl.setFixedWidth(72)
        row.addWidget(self._hp_lbl)

        self.refresh(int(actor.health), int(actor.maxHealth))

    def refresh(self, current: int, maximum: int):
        maximum = max(maximum, 1)
        current = max(current, 0)
        pct = current / maximum
        fill = max(int(pct * 100), 0)
        color = "#4caf50" if pct > 0.5 else ("#ff9800" if pct > 0.25 else "#f44336")
        self._bar_fill.setStyleSheet(
            f"QFrame {{ background: {color}; border-radius: 4px; }}"
        )
        lay = self._bar_bg.layout()
        lay.setStretch(0, fill)
        lay.setStretch(1, max(100 - fill, 0))
        self._hp_lbl.setText(f"{current} / {maximum}")

    def mark_dead(self):
        self._name_lbl.setStyleSheet(
            "color: #666; font-size: 13px; font-weight: bold; "
            "text-decoration: line-through; background: transparent;"
        )
        self._bar_fill.setStyleSheet("QFrame { background: #444; border-radius: 4px; }")
        self._hp_lbl.setText("0 / —")
        self._hp_lbl.setStyleSheet("color: #555; font-size: 12px; background: transparent;")


class PartyHealthWidget(QWidget):
    """
    Vertical list of PartyHealthCards, one per actor.
    Connects to controller.hp_changed and controller.actor_died.
    Right-click the dock title → 'Show on Player Screen' toggle.
    """
    show_on_player_toggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cards: dict = {}   # actor.actor_id → PartyHealthCard

        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        outer.setSpacing(3)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: #181828; }")
        outer.addWidget(scroll)

        self._container = QWidget()
        self._container.setStyleSheet("background: #181828;")
        self._inner = QVBoxLayout(self._container)
        self._inner.setContentsMargins(0, 0, 0, 0)
        self._inner.setSpacing(3)
        self._inner.addStretch(1)
        scroll.setWidget(self._container)

    def populate(self, actors):
        """Build cards for all player actors in the list."""
        for name in list(self._cards):
            self._cards[name].deleteLater()
        self._cards.clear()
        for actor in actors:
            if not getattr(actor, 'is_player', False):
                continue
            card = PartyHealthCard(actor)
            self._cards[actor.actor_id] = card
            self._inner.insertWidget(self._inner.count() - 1, card)

    def update_actor(self, actor, current: int, maximum: int):
        card = self._cards.get(actor.actor_id)
        if card:
            card.refresh(current, maximum)

    def mark_dead(self, actor):
        card = self._cards.get(actor.actor_id)
        if card:
            card.mark_dead()




class TurnGroupFrame(QFrame):
    """
    One collapsible turn block in the combat log.
    Shows a header button (click to expand/collapse) and a body of log lines.
    Right-clicking the header offers 'Set to Current Turn'.
    """
    undo_requested = pyqtSignal(int)   # emits serial

    _HEADER_STYLE = """
        QPushButton {{
            background: {bg}; color: {fg};
            border: {border}; border-radius: 3px;
            text-align: left; padding: 3px 8px;
            font-size: 15px; font-family: Consolas, monospace; font-weight: bold;
        }}
        QPushButton:hover {{ background: #252540; }}
    """

    def __init__(self, label: str, serial: int, accessible: bool, parent=None):
        super().__init__(parent)
        self.serial = serial
        self._accessible = accessible
        self._expanded = True

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 2)
        outer.setSpacing(0)

        self._header_btn = QPushButton(f"▼  {label}")
        self._header_btn.setFlat(True)
        self._header_btn.setCursor(Qt.PointingHandCursor)
        self._header_btn.clicked.connect(self._toggle)
        self._header_btn.setContextMenuPolicy(Qt.CustomContextMenu)
        self._header_btn.customContextMenuRequested.connect(self._on_right_click)
        outer.addWidget(self._header_btn)

        self._content = QWidget()
        content_layout = QVBoxLayout(self._content)
        content_layout.setContentsMargins(16, 0, 0, 4)
        content_layout.setSpacing(1)
        self._content_layout = content_layout
        outer.addWidget(self._content)

        self._apply_style(highlighted=False)

    def add_message(self, text: str):
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lbl.setStyleSheet(
            "color: #ccc; font-size: 18px; font-family: Consolas, monospace;"
            " background: transparent;"
        )
        self._content_layout.addWidget(lbl)

    def _toggle(self):
        self._expanded = not self._expanded
        self._content.setVisible(self._expanded)
        arrow = "▼" if self._expanded else "▶"
        txt = self._header_btn.text()
        self._header_btn.setText(arrow + txt[1:])

    def set_expanded(self, expanded: bool):
        self._expanded = expanded
        self._content.setVisible(expanded)
        arrow = "▼" if expanded else "▶"
        txt = self._header_btn.text()
        self._header_btn.setText(arrow + txt[1:])

    def _on_right_click(self, pos):
        if not self._accessible:
            return
        menu = QMenu(self)
        act = menu.addAction("🔄  Set to Current Turn")
        chosen = menu.exec_(self._header_btn.mapToGlobal(pos))
        if chosen == act:
            self.undo_requested.emit(self.serial)

    def highlight(self, on: bool):
        self._apply_style(highlighted=on)
        if on:
            self.set_expanded(True)

    def _apply_style(self, highlighted: bool):
        if highlighted:
            bg, fg, border = "#3d2a6a", "#c0a0ff", "1px solid #7050bb"
        else:
            bg, fg, border = "#1a1a2a", "#99bbdd", "1px solid #2a2a44"
        self._header_btn.setStyleSheet(
            self._HEADER_STYLE.format(bg=bg, fg=fg, border=border)
        )


class TurnLogWidget(QWidget):
    """
    Collapsible, right-clickable combat log.  Replaces the plain QTextEdit.

    Each turn becomes a TurnGroupFrame header (click to collapse/expand).
    Right-click a header → 'Set to Current Turn' (if it's still in the undo stack).
    """
    undo_requested = pyqtSignal(int)   # emits serial to undo to

    def __init__(self, parent=None):
        super().__init__(parent)
        self._groups: list = []          # list[TurnGroupFrame]
        self._pending_serial: int = 0
        self._oldest_accessible: int = 0
        self._highlighted_group = None   # TurnGroupFrame | None
        self._current_group = None       # TurnGroupFrame | None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setStyleSheet("QScrollArea { border: none; background: #111; }")
        outer.addWidget(self._scroll)

        self._container = QWidget()
        self._container.setStyleSheet("background: #111;")
        self._layout = QVBoxLayout(self._container)
        self._layout.setContentsMargins(4, 4, 4, 4)
        self._layout.setSpacing(2)
        self._layout.addStretch(1)
        self._scroll.setWidget(self._container)

    # ── Public API ─────────────────────────────────────────────────────────

    def prepare_serial(self, serial: int):
        """Tell the widget what serial the NEXT 'Current Turn:' message will use."""
        self._pending_serial = serial

    def set_oldest_accessible(self, oldest: int):
        """Mark groups older than `oldest` as no longer undo-able."""
        self._oldest_accessible = oldest
        for g in self._groups:
            g._accessible = g.serial >= oldest

    def log(self, text: str):
        """Route a log message; auto-starts a new group when a turn header is detected."""
        if text.startswith("Current Turn:"):
            self._start_new_group(text)
        elif self._current_group is not None:
            self._current_group.add_message(text)
        else:
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            lbl.setStyleSheet(
                "color: #aaa; font-size: 18px; font-family: Consolas, monospace;"
                " background: transparent;"
            )
            self._layout.insertWidget(self._layout.count() - 1, lbl)
        QTimer.singleShot(0, self._scroll_to_bottom)

    def truncate_after_serial(self, serial: int):
        """Remove all groups with serial >= `serial`."""
        to_remove = [g for g in self._groups if g.serial >= serial]
        for g in to_remove:
            self._groups.remove(g)
            g.deleteLater()
        self._current_group = self._groups[-1] if self._groups else None
        if self._highlighted_group in to_remove:
            self._highlighted_group = None

    def highlight_group(self, serial: int):
        """Highlight (and expand) the turn group matching `serial`."""
        if self._highlighted_group:
            self._highlighted_group.highlight(False)
            self._highlighted_group = None
        for g in self._groups:
            if g.serial == serial:
                g.highlight(True)
                self._highlighted_group = g
                QTimer.singleShot(0, lambda grp=g: self._scroll.ensureWidgetVisible(grp))
                break

    def clear_highlights(self):
        if self._highlighted_group:
            self._highlighted_group.highlight(False)
            self._highlighted_group = None

    def clear(self):
        for g in list(self._groups):
            g.deleteLater()
        self._groups.clear()
        self._current_group = None
        self._highlighted_group = None

    # ── Internals ──────────────────────────────────────────────────────────

    def _start_new_group(self, label: str):
        serial = self._pending_serial
        accessible = serial >= self._oldest_accessible
        grp = TurnGroupFrame(label, serial, accessible)
        grp.undo_requested.connect(self.undo_requested)
        self._groups.append(grp)
        self._current_group = grp
        self._layout.insertWidget(self._layout.count() - 1, grp)

    def _scroll_to_bottom(self):
        self._scroll.verticalScrollBar().setValue(
            self._scroll.verticalScrollBar().maximum()
        )


class TurnOrderWidget(QWidget):
    def __init__(self):
        super().__init__()
        mainLayout = QVBoxLayout()
        mainLayout.setContentsMargins(4, 4, 4, 4)
        self.box = QWidget()
        mainLayout.addWidget(self.box)
        box_layout = QVBoxLayout()
        box_layout.setContentsMargins(4, 4, 4, 4)
        self.box.setLayout(box_layout)

        # Scroll area so icons don't get clipped when dock is narrow
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setStyleSheet("QScrollArea { border: none; }")
        scroll.setFixedHeight(88)
        box_layout.addWidget(scroll)

        icon_container = QWidget()
        layout = QHBoxLayout(icon_container)
        layout.setSpacing(10)
        layout.setContentsMargins(4, 4, 4, 4)
        scroll.setWidget(icon_container)

        # Placeholder icons
        placeholder_pix = QPixmap(50, 50)
        placeholder_pix.fill(Qt.darkGray)

        # Current turn icon
        self.current_icon = QLabel()
        self.current_icon.setPixmap(placeholder_pix)
        self.current_icon.setFixedSize(54, 54)
        self.current_icon.setScaledContents(True)

        self.captions = []

        def add_portrait(icon):
            column = QVBoxLayout()
            column.setSpacing(2)
            column.addWidget(icon, alignment=Qt.AlignCenter)
            label = QLabel()
            label.setFixedWidth(86)
            label.setAlignment(Qt.AlignCenter)
            label.setStyleSheet("font-size: 13px;")
            column.addWidget(label)
            self.captions.append(label)
            layout.addLayout(column)

        add_portrait(self.current_icon)

        # Next 5 turn icons
        self.next_icons = []
        for _ in range(5):
            lbl = QLabel()
            lbl.setPixmap(placeholder_pix)
            lbl.setFixedSize(48, 48)
            lbl.setScaledContents(True)
            add_portrait(lbl)
            self.next_icons.append(lbl)

        layout.addStretch()
        self.setLayout(mainLayout)
    
    def applyFonts(self, textScale):
        """Apply font scaling from textScale object."""
        set_font(self.box, textScale.size(textScale.MD), QFont.Bold)

    def update_icons(self, pixmaps: list):
        """Feed [current_pixmap, next1, next2, ...] — mirrors to a player-screen copy."""
        icons = [self.current_icon] + self.next_icons
        for lbl, px in zip(icons, pixmaps):
            lbl.setPixmap(px.scaled(lbl.width(), lbl.height(),
                                    Qt.KeepAspectRatio, Qt.SmoothTransformation))
    
    


class TurnActionPanel(QWidget):
    def __init__(self):
        super().__init__()
        self._textScale = None
        box = QWidget()
        final_layout = QVBoxLayout()
        final_layout.setContentsMargins(6, 6, 6, 6)
        final_layout.setSpacing(0)
        final_layout.addWidget(box)
        main_layout = QVBoxLayout()
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(8, 8, 8, 8)
        box.setLayout(main_layout)
        # -------------------------------
        # TURN INDICATOR
        # -------------------------------
        self.turn_label = QLabel("Awaiting initiative")
        self.turn_label.setWordWrap(True)
        self.turn_label.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.turn_label)

        # -------------------------------
        # HEALTH BAR
        # -------------------------------
        health_layout = QHBoxLayout()
        self.health_bar = QProgressBar()
        self.health_bar.setValue(0)
        self.health_bar.setTextVisible(False)
        health_layout.addWidget(self.health_bar)

        self.health_label = QLabel("—")
        health_layout.addWidget(self.health_label)

        main_layout.addLayout(health_layout)

       # ================= 3-WAY SPLITTER =================
        # Pane 1: Spell Slots
        spell_pane = QWidget()
        spell_pane_layout = QVBoxLayout(spell_pane)
        spell_pane_layout.setContentsMargins(0, 0, 0, 0)
        spell_pane_layout.setSpacing(4)

        self.spell_slot_title = QLabel("Spell Slots")
        self.spell_slot_title.setStyleSheet("font-weight: bold; margin-top: 6px;")
        spell_pane_layout.addWidget(self.spell_slot_title)

        self.spell_slot_scroll = QScrollArea()
        self.spell_slot_scroll.setWidgetResizable(True)
        self.spell_slot_scroll.setMinimumHeight(40)
        self.spell_slot_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.spell_slot_container = QWidget()
        self.spell_slot_layout = QVBoxLayout(self.spell_slot_container)
        self.spell_slot_layout.setContentsMargins(4, 4, 4, 4)
        self.spell_slot_layout.setSpacing(6)
        self.spell_slot_scroll.setWidget(self.spell_slot_container)
        spell_pane_layout.addWidget(self.spell_slot_scroll)
        self.spell_slot_widgets = {}

        # Pane 2: Action + Bonus Action groups
        actions_pane = QWidget()
        actions_pane_layout = QVBoxLayout(actions_pane)
        actions_pane_layout.setContentsMargins(0, 0, 0, 0)
        actions_pane_layout.setSpacing(4)

        action_group = QGroupBox("Action")
        action_group.setStyleSheet(
            "QGroupBox { border: 1px solid #555; border-radius: 4px; margin-top: 20px; padding-top: 6px; }"
            "QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 8px; top: -2px; color: #ccc; }"
        )
        action_group_layout = QVBoxLayout(action_group)
        action_group_layout.setContentsMargins(6, 4, 6, 4)
        action_group_layout.setSpacing(4)

        actionBox = QHBoxLayout()
        self.actionLbl = QLabel('Action:')
        actionBox.addWidget(self.actionLbl)
        self.action_dropdown = GroupedComboBox()
        self.action_dropdown.addItems(["Attack", "Cast Spell", "Dash", "Use Item"])
        actionBox.addWidget(self.action_dropdown, 1)
        action_group_layout.addLayout(actionBox)

        self.select_target_button = QPushButton("Select Target")
        self.select_target_button.setCheckable(True)
        self.select_target_button.setToolTip("Click to enter target-selection mode, then click a hex on the map")
        self.select_target_button.setStyleSheet(
            "QPushButton:checked { background-color: #8b1a1a; color: #ffffff; border: 2px solid #ff4444; border-radius: 4px; }"
        )
        action_group_layout.addWidget(self.select_target_button)

        targets_layout = QHBoxLayout()
        self.targets_title_label = QLabel("Targets:")
        targets_layout.addWidget(self.targets_title_label)
        self.targets_label = QLabel("")
        self.targets_label.setWordWrap(True)
        targets_layout.addWidget(self.targets_label)
        action_group_layout.addLayout(targets_layout)

        self.move_Action_layout = QHBoxLayout()
        self.move_input = QPushButton('Move')
        self.move_input.setToolTip("Move the current actor to the highlighted hex on the map")
        self.move_Action_layout.addWidget(self.move_input)
        self.take_turn_button = QPushButton("Take Turn")
        self.take_turn_button.setToolTip("Execute the selected action for the current actor")
        self.take_turn_button.setProperty("class", "primary")
        self.move_Action_layout.addWidget(self.take_turn_button)
        action_group_layout.addLayout(self.move_Action_layout)

        actions_pane_layout.addWidget(action_group, stretch=1)

        bonus_group = QGroupBox("Bonus Action")
        bonus_group.setStyleSheet(
            "QGroupBox { border: 1px solid #6030a0; border-radius: 4px; margin-top: 20px; padding-top: 6px; }"
            "QGroupBox::title { subcontrol-origin: margin; subcontrol-position: top left; left: 8px; top: -2px; color: #c080ff; }"
        )
        bonus_group_layout = QVBoxLayout(bonus_group)
        bonus_group_layout.setContentsMargins(6, 4, 6, 4)
        bonus_group_layout.setSpacing(4)

        bonusActionBox = QHBoxLayout()
        self.bonusActionLbl = QLabel('Bonus Action:')
        bonusActionBox.addWidget(self.bonusActionLbl)
        self.bonus_action_dropdown = GroupedComboBox()
        self.bonus_action_dropdown.addItems(["—"])
        bonusActionBox.addWidget(self.bonus_action_dropdown, 1)
        bonus_group_layout.addLayout(bonusActionBox)

        self.select_bonus_target_button = QPushButton("Select Bonus Target")
        self.select_bonus_target_button.setCheckable(True)
        self.select_bonus_target_button.setToolTip("Click to enter target-selection mode for the bonus action, then click a hex on the map")
        self.select_bonus_target_button.setStyleSheet(
            "QPushButton:checked { background-color: #4a1a6e; color: #ffffff; border: 2px solid #c080ff; border-radius: 4px; }"
        )
        bonus_group_layout.addWidget(self.select_bonus_target_button)

        bonus_targets_layout = QHBoxLayout()
        self.bonus_targets_title_label = QLabel("Bonus Targets:")
        bonus_targets_layout.addWidget(self.bonus_targets_title_label)
        self.bonus_targets_label = QLabel("")
        self.bonus_targets_label.setWordWrap(True)
        bonus_targets_layout.addWidget(self.bonus_targets_label)
        bonus_group_layout.addLayout(bonus_targets_layout)

        self.bonus_take_turn_button = QPushButton("Use Bonus Action")
        self.bonus_take_turn_button.setStyleSheet(
            "QPushButton { background-color: #2a1a3e; color: #c080ff; border: 1px solid #6030a0; "
            "border-radius: 4px; padding: 4px; }"
            "QPushButton:hover { background-color: #3a2050; }"
            "QPushButton:disabled { background-color: #1a1a2e; color: #555; border-color: #333; }"
        )
        bonus_group_layout.addWidget(self.bonus_take_turn_button)

        actions_pane_layout.addWidget(bonus_group, stretch=1)

        # 2-way splitter: Spell Slots | Actions
        # (Game Log is now a separate dockable widget — see MapWidget)
        self._slot_log_splitter = QSplitter(Qt.Vertical)
        self._slot_log_splitter.addWidget(spell_pane)
        self._slot_log_splitter.addWidget(actions_pane)
        self._slot_log_splitter.setStretchFactor(0, 1)
        self._slot_log_splitter.setStretchFactor(1, 2)
        self._slot_log_splitter.setSizes([120, 280])
        self._slot_log_splitter.setChildrenCollapsible(False)
        main_layout.addWidget(self._slot_log_splitter, stretch=1)

        # turn_log is injected by MapWidget after construction
        self.turn_log: TurnLogWidget | None = None

        # -------------------------------
        # End Turn button
        # -------------------------------
        self.endTurnButton = QPushButton('End Turn')
        self.endTurnButton.setToolTip("End the current actor's turn without taking an action")

        main_layout.addWidget(self.endTurnButton)

        # ---------------- CONCENTRATION STATUS ----------------
        self.concentration_label = QLabel()
        self.concentration_label.setStyleSheet(
            "color: #c080ff; font-style: italic; padding: 2px 0;"
        )
        self.concentration_label.setAlignment(Qt.AlignCenter)
        self.concentration_label.setVisible(False)
        main_layout.addWidget(self.concentration_label)

        # Restrained status label
        self.restrained_label = QLabel("⛓️ Restrained — speed 0")
        self.restrained_label.setStyleSheet(
            "color: #e0a020; font-style: italic; padding: 2px 0;"
        )
        self.restrained_label.setAlignment(Qt.AlignCenter)
        self.restrained_label.setVisible(False)
        main_layout.addWidget(self.restrained_label)

        self.setLayout(final_layout)

    def applyFonts(self, textScale):
        self._textScale = textScale
        set_font(self.turn_label, textScale.size(textScale.LG), QFont.Bold)
        set_font(self.health_label, textScale.size(textScale.SM))
        set_font(self.spell_slot_title, textScale.size(textScale.MD), QFont.Bold)

        
        set_font(self.actionLbl, textScale.size(textScale.SM))
        set_font(self.action_dropdown, textScale.size(textScale.SM))
        set_font(self.bonusActionLbl, textScale.size(textScale.SM))
        set_font(self.bonus_action_dropdown, textScale.size(textScale.SM))
        set_font(self.select_bonus_target_button, textScale.size(textScale.SM))
        set_font(self.bonus_targets_title_label, textScale.size(textScale.SM))
        set_font(self.bonus_targets_label, textScale.size(textScale.SM))
        set_font(self.targets_title_label, textScale.size(textScale.SM))
        set_font(self.targets_label, textScale.size(textScale.SM))

        
        set_font(self.endTurnButton, textScale.size(textScale.SM))
        set_font(self.move_input, textScale.size(textScale.SM))
        set_font(self.take_turn_button, textScale.size(textScale.SM))
        set_font(self.bonus_take_turn_button, textScale.size(textScale.SM))

        # Apply font to grouped boxes and their title
        for child in self.findChildren(QGroupBox):
            set_font(child, textScale.size(textScale.MD), QFont.Bold)
    
    def set_encounter_active(self, active: bool):
        """Enable or disable all interactive turn controls based on encounter state."""
        self.action_dropdown.setEnabled(active)
        self.select_target_button.setEnabled(active)
        self.move_input.setEnabled(active)
        self.take_turn_button.setEnabled(active)
        self.bonus_action_dropdown.setEnabled(active)
        self.select_bonus_target_button.setEnabled(active)
        self.bonus_take_turn_button.setEnabled(active)
        self.endTurnButton.setEnabled(active)

    def clearLayout(self, layout):
        while layout.count():
            item = layout.takeAt(0)

            if item.widget():
                item.widget().deleteLater()

            elif item.layout():
                self.clearLayout(item.layout())


    def buildSpellSlots(self, actor):
        if not self._textScale:
            return  # fonts not initialized yet

        # Clear existing widgets
        self.clearLayout(self.spell_slot_layout)
        self.spell_slot_widgets.clear()

        if getattr(actor, 'is_player', False):
            # --- Player: show spell slots by level ---
            slot_data = actor.spellSlots
            maxSlots = actor.maxSpellSlots

            for level in sorted(slot_data.keys()):
                if level == '0':
                    continue
                max_slots = maxSlots[level]
                remaining = slot_data[level]
                if max_slots == 0:
                    continue

                lbl = QLabel(f"Level {level}")
                set_font(lbl, self._textScale.size(self._textScale.SM), QFont.Bold)
                self.spell_slot_layout.addWidget(lbl)

                row = QHBoxLayout()
                row.setSpacing(4)
                self.spell_slot_widgets[level] = []

                for i in range(max_slots):
                    slot = QCheckBox()
                    slot.setEnabled(False)
                    slot.setChecked(i < remaining)
                    box_size = self._textScale.size(self._textScale.XS)
                    slot.setFixedSize(box_size + 4, box_size + 4)
                    slot.setStyleSheet(f"""
                        QCheckBox::indicator {{
                            width: {box_size}px;
                            height: {box_size}px;
                            border: 2px solid #999;
                            background: #222;
                        }}
                        QCheckBox::indicator:checked {{
                            background: #66ccff;
                        }}
                    """)
                    row.addWidget(slot)
                    self.spell_slot_widgets[level].append(slot)

                row.addStretch()
                self.spell_slot_layout.addLayout(row)

        else:
            from engine.rules import available
            for name, (recharge, uses) in getattr(actor, 'limits', {}).items():
                details = []
                if uses is not None:
                    details.append(f'{actor.remainingUses[name]}/{uses} uses')
                if recharge:
                    status = 'ready' if available(actor, name) else 'waiting'
                    details.append(f'{status} · recharge {recharge}+' if recharge < 6 else f'{status} · recharge 6')
                label = QLabel(f"{name} · {', '.join(details)}")
                label.setWordWrap(True)
                self.spell_slot_layout.addWidget(label)

            # --- Monster: show each spell with checkboxes for remaining uses ---
            spells = getattr(actor, 'spells', {})
            for spell_name, entry in spells.items():
                # Monster spell format: [remaining_uses, spell_dict]
                if not isinstance(entry, list) or len(entry) < 2:
                    continue
                remaining, spell_dict = entry[0], entry[1]
                if spell_dict.get('combat', 'n') == 'n':
                    continue

                # Derive max uses: we don't store it separately, so use remaining as
                # a rough proxy (it only decreases, so max = remaining + used; we
                # reconstruct on first call from the actor's initial state if available).
                max_uses = getattr(actor, '_spell_max_uses', {}).get(spell_name, remaining)

                if max_uses > 12:
                    uses = "At will" if max_uses >= 9999 else f"{remaining}/{max_uses}"
                    self.spell_slot_layout.addWidget(QLabel(f"{spell_name} · {uses}"))
                    continue
                lbl = QLabel(spell_name)
                set_font(lbl, self._textScale.size(self._textScale.SM), QFont.Bold)
                self.spell_slot_layout.addWidget(lbl)

                row = QHBoxLayout()
                row.setSpacing(4)
                self.spell_slot_widgets[spell_name] = []

                for i in range(max(max_uses, 1)):
                    slot = QCheckBox()
                    slot.setEnabled(False)
                    slot.setChecked(i < remaining)
                    box_size = self._textScale.size(self._textScale.XS)
                    slot.setFixedSize(box_size + 4, box_size + 4)
                    slot.setStyleSheet(f"""
                        QCheckBox::indicator {{
                            width: {box_size}px;
                            height: {box_size}px;
                            border: 2px solid #999;
                            background: #222;
                        }}
                        QCheckBox::indicator:checked {{
                            background: #66ccff;
                        }}
                    """)
                    row.addWidget(slot)
                    self.spell_slot_widgets[spell_name].append(slot)

                row.addStretch()
                self.spell_slot_layout.addLayout(row)

        self._slot_log_splitter.widget(0).setVisible(self.spell_slot_layout.count() > 0)



    def log(self, text):
        """Append text to the combat log."""
        if self.turn_log is not None:
            self.turn_log.log(text)

    def set_concentration(self, caster_name: str, spell_name: str):
        """Show a concentration indicator below the action buttons."""
        self.concentration_label.setText(f"🔮 {caster_name} concentrating: {spell_name}")
        self.concentration_label.setVisible(True)

    def clear_concentration(self):
        """Hide the concentration indicator."""
        self.concentration_label.setVisible(False)
        self.concentration_label.setText("")

    def set_restrained(self, save_type: str, dc: int):
        """Show restrained status indicator."""
        self.restrained_label.setText(f"⛓️ Restrained — speed 0 (Break Free: {save_type} DC {dc})")
        self.restrained_label.setVisible(True)

    def clear_restrained(self):
        """Hide the restrained indicator."""
        self.restrained_label.setVisible(False)


    def update_turn_panel(self, actor, turnChoices, turnChoice):
        """
        Update the entire turn panel with new values.

        :param turn_name: str, text for whose turn it is
        :param current_health: int, current health value
        :param max_health: int, maximum health value
        :param actions: list of str, available actions for dropdown
        :param selected_action: str, currently selected action
        :param targets: str, text for targets input
        :param move_coords: str, text for move coords input
        """
        # Update turn label
        
        self.turn_label.setText(f"Current Turn: {actor.name}")

        # Show/hide restrained indicator
        restrained = getattr(actor, 'restrained', [])
        if restrained:
            self.set_restrained(restrained[0], restrained[1])
        else:
            self.clear_restrained()

        # Update health bar and health text
        
        self.health_bar.setMaximum(int(actor.maxHealth))
        self.health_bar.setValue(int(actor.health))
        self.health_label.setText(f"{actor.health} / {actor.maxHealth}")

        # Separate action and bonus action choices
        action_choices = [x for x in turnChoices if getattr(x, 'action_type', 'action') == 'action']
        bonus_choices  = [x for x in turnChoices if getattr(x, 'action_type', 'action') == 'bonus_action']

        # Update action dropdown
        actions = [x.name for x in action_choices]
        self.action_dropdown.clear()
        # add weapon to actions
        self.action_dropdown.addHeader('Weapons')
        for weap in actor.weaponList:
            if weap.name in actions:    
                self.action_dropdown.addItemToGroup(weap.name, data=weap.name)
                sequence = getattr(actor, 'attackSequences', {}).get(weap.name)
                if sequence:
                    self.action_dropdown.model.item(self.action_dropdown.count() - 1).setToolTip(
                        ' → '.join(sequence))
                actions.remove(weap.name)

        self.action_dropdown.addHeader('Spells')
        # add spells to dropdown
        spells = actor.spells  # dictionary of spells
        # Monster spells: {name: [count, spell_dict]}  Player spells: {name: spell_dict}
        def _spell_dict(data):
            return data[1] if isinstance(data, list) else data

        # Build dictionary grouping spell names by level
        level_groups = {}
        for spell_name, data in spells.items():
            lvl = _spell_dict(data).get("lvl", 0)
            level_groups.setdefault(lvl, []).append(spell_name)

        # Loop levels in ascending order (action dropdown only — action_type == 'action')
        for lvl in sorted(level_groups.keys()):
            if any(x in actions for x in level_groups[lvl]):
                header_text = f"\nLevel {lvl} Spells"
                self.action_dropdown.addHeader(header_text)
                for spell_name in sorted(level_groups[lvl]):
                    if spell_name in actions:
                        self.action_dropdown.addItemToGroup(spell_name, data=_spell_dict(spells[spell_name]))
                        actions.remove(spell_name)
        specials = [x.name for x in action_choices if x.type == 'special']
        if specials:
            self.action_dropdown.addHeader('Special attacks')
            for name in specials:
                self.action_dropdown.addItemToGroup(name, data=name)
                spec = actor.specialActions[name]
                parts = [f"{dice} {kind}" for dice, kind in spec.get("damage", [])]
                if spec.get("condition"):
                    parts.append(spec["condition"])
                detail = (f"Attack +{spec['attackMod']} · {spec['bounce']} bounces" if spec.get('bounce')
                          else f"Place within {spec['range']} ft" if spec.get('field')
                          else f"{spec['shape'].title()} · DC {spec['dc']} {spec['save']}")
                self.action_dropdown.model.item(self.action_dropdown.count() - 1).setToolTip(
                    detail + " · " + " + ".join(parts))
                actions.remove(name)
        self.action_dropdown.addHeader('Other')
        for item in actions:
            self.action_dropdown.addItemToGroup(item, data=item)

        # ---- Bonus action dropdown ----
        self.bonus_action_dropdown.clear()
        b_names = [x.name for x in bonus_choices]
        if b_names:
            self.bonus_action_dropdown.addHeader('Bonus actions')
            for spell_name, data in spells.items():
                if spell_name in b_names:
                    self.bonus_action_dropdown.addItemToGroup(spell_name, data=_spell_dict(spells[spell_name]))
                    b_names.remove(spell_name)
            # remaining (non-spell) bonus actions
            for item in b_names:
                self.bonus_action_dropdown.addItemToGroup(item, data=item)
            self.bonus_action_dropdown.setEnabled(True)
            self.bonus_take_turn_button.setEnabled(True)
            # Auto-select first real (non-header) item so the label isn't stuck on the header
            for i in range(self.bonus_action_dropdown.count()):
                if not self.bonus_action_dropdown.isHeader(i):
                    self.bonus_action_dropdown.setCurrentIndex(i)
                    break
        else:
            self.bonus_action_dropdown.addItem("—")
            self.bonus_action_dropdown.setEnabled(False)
            self.bonus_take_turn_button.setEnabled(False)

        # Set selected action — point at the correct dropdown based on action_type
        selected_action = turnChoice.name
        if getattr(turnChoice, 'action_type', 'action') == 'bonus_action':
            index = self.bonus_action_dropdown.findText(selected_action)
            if index >= 0:
                self.bonus_action_dropdown.setCurrentIndex(index)
        else:
            index = self.action_dropdown.findText(selected_action)
            if index >= 0:
                self.action_dropdown.setCurrentIndex(index)

        # Update targets input
        #targets = str(turnChoice.targets)
        targets = ''
        for target in turnChoice.targets:
            targets += ' ' + str(target) + ','
        targets = targets[:-1] if targets else ""
        self.targets_label.setText(targets)

        # Update move coords input
        move_coords = str(turnChoice.moveCoord)
        #self.move_input.setText(move_coords)


def _expand_polygon(poly: QPolygonF, padding: float) -> QPolygonF:
    """Return a copy of poly with each vertex pushed outward from the centroid by `padding` pixels."""
    cx = sum(poly[i].x() for i in range(poly.count())) / poly.count()
    cy = sum(poly[i].y() for i in range(poly.count())) / poly.count()
    points = []
    for i in range(poly.count()):
        dx = poly[i].x() - cx
        dy = poly[i].y() - cy
        length = math.hypot(dx, dy)
        if length > 0:
            scale = (length + padding) / length
        else:
            scale = 1.0
        points.append(QPointF(cx + dx * scale, cy + dy * scale))
    return QPolygonF(points)


class PlayerMapView(QGraphicsView):
    """Non-interactive view that shares the main scene and paints opaque fog over fogged hexes."""

    # Semi-transparent red colour that mirrors coneFill — used to show targeting through fog
    _TARGETING_COLOR = QColor(255, 60, 60, 200)

    def __init__(self, scene):
        super().__init__(scene)
        self._fog_hex_items: list = []   # reference to CustomGraphicsView.hex_items
        self._fog_indices: set = set()
        self._target_indices: set = set()   # hexes currently highlighted for targeting

    def set_hex_items(self, hex_items: list):
        self._fog_hex_items = hex_items

    def update_fog(self, fog_indices: set):
        self._fog_indices = set(fog_indices)
        if self.scene():
            self.scene().update()

    def update_target_highlight(self, target_indices: set):
        self._target_indices = set(target_indices)
        if self.scene():
            self.scene().update()

    def drawForeground(self, painter, rect):
        """Paint fully-opaque fog polygons on top of all scene content.

        Each polygon is expanded by a few pixels so actor icons and their
        red turn-indicator outlines (which extend beyond the hex boundary)
        are fully hidden.

        Hexes that are currently highlighted for spell/attack targeting are
        shown through the fog with a red tint — the player can see the area
        being targeted but not any actors hidden inside the fog.
        """
        super().drawForeground(painter, rect)
        if not self._fog_indices or not self._fog_hex_items:
            return
        painter.save()
        painter.setPen(QPen(Qt.NoPen))

        for idx in self._fog_indices:
            if idx >= len(self._fog_hex_items):
                continue
            hex_item = self._fog_hex_items[idx]
            poly = hex_item.mapToScene(hex_item.polygon())
            expanded = _expand_polygon(poly, 10)

            if idx in self._target_indices:
                # Hex is targeted — draw opaque fog first to hide actors/outlines,
                # then overlay a bright targeting colour on top so the player sees the area
                painter.setBrush(QBrush(QColor(20, 20, 30, 255)))
                painter.drawPolygon(expanded)
                painter.setBrush(QBrush(self._TARGETING_COLOR))
                painter.drawPolygon(poly)
            else:
                painter.setBrush(QBrush(QColor(20, 20, 30, 255)))
                painter.drawPolygon(expanded)

        painter.restore()



class _PlayerCurrentTurnWidget(QWidget):
    """Read-only card showing whose turn it currently is (for the player screen)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background: #1e1e2e;")
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(10)

        self._icon = QLabel()
        self._icon.setFixedSize(52, 52)
        self._icon.setScaledContents(True)
        px = QPixmap(52, 52)
        px.fill(QColor(60, 60, 80))
        self._icon.setPixmap(px)
        row.addWidget(self._icon)

        col = QVBoxLayout()
        col.setSpacing(2)
        sub = QLabel("Current Turn")
        sub.setStyleSheet("color: #888; font-size: 13px; background: transparent;")
        self._name = QLabel("—")
        self._name.setStyleSheet(
            "color: #ffffff; font-size: 20px; font-weight: bold; background: transparent;"
        )
        col.addWidget(sub)
        col.addWidget(self._name)
        row.addLayout(col)
        row.addStretch()

    def set_actor(self, actor):
        if actor is None:
            self._name.setText("—")
            return
        self._name.setText(actor.name)
        px = _get_actor_pixmap(actor)
        self._icon.setPixmap(
            px.scaled(52, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )


class SecondaryMapWindow(QMainWindow):
    """Read-only mirror of the encounter map for display on a second screen.

    Shares the same QGraphicsScene as the main CustomGraphicsView so all
    updates (movement, highlights, outlines) are reflected automatically.
    The PlayerMapView subclass paints opaque fog over fogged hexes.
    """

    def __init__(self, scene, hex_items, fog_indices, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Player Map View")
        self.resize(900, 700)

        self._view = PlayerMapView(scene)
        self._view.set_hex_items(hex_items)
        self._view.update_fog(fog_indices)
        self._view.setRenderHints(
            QPainter.Antialiasing | QPainter.SmoothPixmapTransform
        )
        # Disable all interaction — this window is purely for display
        self._view.setInteractive(False)
        self._view.setDragMode(QGraphicsView.NoDrag)
        self._view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._view.setFrameShape(QFrame.NoFrame)
        self._view.setBackgroundBrush(QBrush(QColor(20, 20, 20)))

        self.setCentralWidget(self._view)
        self._health_dock = None      # party health dock
        self._turn_order_dock = None  # turn order mirror dock
        self._cur_turn_dock = None    # current turn info dock
        self._fit()

    # ── Fog / targeting relay ───────────────────────────────────────────────

    def update_fog(self, fog_indices: set):
        """Relay fog changes from the main view to the player view."""
        self._view.update_fog(fog_indices)

    def update_target_highlight(self, target_indices: set):
        """Relay targeting highlight changes to the player view."""
        self._view.update_target_highlight(target_indices)

    # ── Party health panel ──────────────────────────────────────────────────

    def set_party_health_visible(self, actors, visible: bool):
        """Show or hide a read-only party health panel on the player screen."""
        if visible:
            if self._health_dock is None:
                self._phw = PartyHealthWidget()
                self._health_dock = QDockWidget("Party Health", self)
                self._health_dock.setAllowedAreas(Qt.AllDockWidgetAreas)
                self._health_dock.setFeatures(
                    QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
                )
                self._health_dock.setWidget(self._phw)
                self.addDockWidget(Qt.BottomDockWidgetArea, self._health_dock)
            self._phw.populate(actors)
            for card in self._phw._cards.values():
                card.setEnabled(False)
            self._health_dock.setVisible(True)
        else:
            if self._health_dock is not None:
                self._health_dock.setVisible(False)

    def update_actor_health(self, actor, current: int, maximum: int):
        if self._health_dock is not None and self._health_dock.isVisible():
            self._phw.update_actor(actor, current, maximum)

    def mark_actor_dead(self, actor):
        if self._health_dock is not None and self._health_dock.isVisible():
            self._phw.mark_dead(actor)

    # ── Turn order mirror ───────────────────────────────────────────────────

    def set_turn_order_visible(self, visible: bool):
        """Show or hide a read-only turn order strip on the player screen."""
        if visible:
            if self._turn_order_dock is None:
                self._player_turn_order = TurnOrderWidget()
                # Disable interaction on all children
                self._player_turn_order.setEnabled(False)
                self._turn_order_dock = QDockWidget("Turn Order", self)
                self._turn_order_dock.setAllowedAreas(Qt.AllDockWidgetAreas)
                self._turn_order_dock.setFeatures(
                    QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
                )
                self._turn_order_dock.setWidget(self._player_turn_order)
                self.addDockWidget(Qt.TopDockWidgetArea, self._turn_order_dock)
            self._turn_order_dock.setVisible(True)
        else:
            if self._turn_order_dock is not None:
                self._turn_order_dock.setVisible(False)

    def update_turn_order(self, pixmaps: list):
        """Push fresh icon pixmaps to the player-screen turn order strip."""
        if self._turn_order_dock is not None and self._turn_order_dock.isVisible():
            self._player_turn_order.update_icons(pixmaps)

    # ── Current turn info panel ─────────────────────────────────────────────

    def set_current_turn_visible(self, visible: bool):
        """Show or hide a read-only current-turn info card on the player screen."""
        if visible:
            if self._cur_turn_dock is None:
                self._player_cur_turn = _PlayerCurrentTurnWidget()
                self._cur_turn_dock = QDockWidget("Current Turn", self)
                self._cur_turn_dock.setAllowedAreas(Qt.AllDockWidgetAreas)
                self._cur_turn_dock.setFeatures(
                    QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
                )
                self._cur_turn_dock.setWidget(self._player_cur_turn)
                self.addDockWidget(Qt.TopDockWidgetArea, self._cur_turn_dock)
                if self._turn_order_dock is not None:
                    self.splitDockWidget(
                        self._turn_order_dock, self._cur_turn_dock, Qt.Horizontal
                    )
            self._cur_turn_dock.setVisible(True)
        else:
            if self._cur_turn_dock is not None:
                self._cur_turn_dock.setVisible(False)

    def update_current_turn(self, actor):
        """Push actor name + icon to the player-screen current-turn card."""
        if self._cur_turn_dock is not None and self._cur_turn_dock.isVisible():
            self._player_cur_turn.set_actor(actor)

    # ── Layout helpers ──────────────────────────────────────────────────────

    def _fit(self):
        """Scale the view so the whole scene is visible."""
        scene = self._view.scene()
        if scene:
            self._view.fitInView(scene.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event):
        super().showEvent(event)
        self._fit()


class MapWidget(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        global gViewer

        # Accept either a SimController (new) or a bare interactiveEncounter (legacy).
        from controller import SimController
        if isinstance(controller, SimController):
            self.controller = controller
        else:
            # Wrap legacy encounter so the rest of the code is uniform
            self.controller = SimController(controller)

        # Convenience alias — all internal code uses this directly
        self.myEncounter = self.controller.encounter

        self.installEventFilter(self)

        # ------------------------------------------------------------------
        # MENU BAR  (QMainWindow provides self.menuBar() for free)
        # ------------------------------------------------------------------
        file_menu = self.menuBar().addMenu("File")
        save_action = QAction("Save Encounter", self)
        save_action.setShortcut("Ctrl+S")
        save_action.triggered.connect(self.saveEncounter)
        file_menu.addAction(save_action)
        file_menu.addSeparator()
        self.save_layout_action = file_menu.addAction("Save Layout…")
        self.load_layout_action = file_menu.addAction("Load Layout…")
        self.simulate_layout_action = file_menu.addAction("Simulate prepared map")
        self.save_layout_action.triggered.connect(self._save_layout)
        self.load_layout_action.triggered.connect(self._load_layout)

        self._build_environment_menu()
        view_menu = self.menuBar().addMenu("View")
        guide = self.menuBar().addMenu("Help").addAction("Map and combat controls")
        guide.triggered.connect(lambda: QMessageBox.information(
            self, "Map and combat controls",
            "Before combat, drag tokens to place them. Use Walls and Fog to prepare the scene. "
            "File → Save Layout keeps the terrain and starting slots for reuse.\n\n"
            "Scroll to zoom. Ctrl+0 fits the whole map. F5 begins combat. "
            "Use Control to choose who takes their own actions and Dice for physical rolls.\n\n"
            "Ctrl+S saves the session. Ctrl+Z restores the latest turn checkpoint. "
            "Use View to reopen a closed panel."
        ))

        # ------------------------------------------------------------------
        # CENTRAL WIDGET: map toolbar + hex grid view
        # ------------------------------------------------------------------
        # Wider dock separators give a clearer visual gap between panels
        self.setStyleSheet(
            "QMainWindow::separator { width: 6px; height: 6px; background: #2a2a3a; }"
            "QMainWindow::separator:hover { background: #4a4a6a; }"
        )

        self.map_frame = QFrame()
        map_frame_layout = QVBoxLayout(self.map_frame)
        map_frame_layout.setContentsMargins(6, 6, 6, 6)
        map_frame_layout.setSpacing(6)

        # A native toolbar can overflow actions into a menu instead of forcing
        # the combat window wider than the display.
        self.map_toolbar = QToolBar("Map tools", self)
        self.map_toolbar.setMovable(False)
        self.map_toolbar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.map_toolbar.setStyleSheet(
            "QToolBar { spacing: 4px; border: 0; padding: 3px; }"
            "QToolButton { padding: 6px 10px; border-radius: 4px; }"
            "QToolButton:hover { background-color: rgba(90, 140, 200, 55); }"
            "QToolButton:checked { background-color: #236397; color: white; }"
        )
        self.addToolBar(self.map_toolbar)
        view_menu.addAction(self.map_toolbar.toggleViewAction())

        def tool(title, tip, handler, checkable=False):
            action = self.map_toolbar.addAction(title)
            action.setCheckable(checkable)
            action.setToolTip(tip)
            action.triggered.connect(handler)
            return action

        tool("Fit map", "Show the whole map (Ctrl+0)", lambda: self.map_view.fit_map()).setShortcut("Ctrl+0")
        self.distance_button = tool("Measure", "Click two hexes to measure the path",
                                    self._toggle_distance_mode, True)
        self.wall_button = tool("Walls", "Mark impassable hexes", self._toggle_wall_mode, True)
        self.fog_button = tool("Fog", "Hide hexes on the player display", self._toggle_fog_mode, True)
        self.player_view_button = tool("Player view", "Show the map on a second monitor",
                                       self._toggle_player_view, True)
        self.map_toolbar.addSeparator()
        self.manual_dice_button = tool("Dice", "Choose who rolls physical dice",
                                       self.openManualRollersDialog)
        self.manual_actions_button = tool("Control", "Choose who controls each actor",
                                          self.openManualActionsDialog)
        self.damage_tracker_button = tool("Damage", "Show damage dealt by each player",
                                          self._open_damage_tracker)
        self.undo_button = tool("Undo turn", "Return to the last turn checkpoint (Ctrl+Z)",
                                self.undoTurn)

        # ---- Map view ----
        self.map_view = CustomGraphicsView(self.myEncounter)
        gViewer = self.map_view
        self.map_view.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.map_view.setFrameShape(QFrame.Box)
        self.map_view.setMinimumWidth(300)
        map_frame_layout.addWidget(self.map_view, stretch=1)

        self.map_view.affectedSaved.connect(self.updateTargets)

        # ---- Start button at bottom of central area ----
        self.start_button = QPushButton("Start encounter   F5")
        self.start_button.setFixedHeight(40)
        self.start_button.setToolTip("Begin the combat encounter (F5)")
        self.start_button.setProperty("class", "primary")
        self.start_button.clicked.connect(self.run_command)
        map_frame_layout.addWidget(self.start_button)

        self.setCentralWidget(self.map_frame)

        # ---- Status bar ----
        self._map_status = self.statusBar()
        self._map_status.showMessage("Place actors, then press F5 to begin combat.")

        # ---- Keyboard shortcuts ----
        from PyQt5.QtWidgets import QShortcut
        from PyQt5.QtGui import QKeySequence
        QShortcut(QKeySequence("F5"), self, self.start_button.click)
        QShortcut(QKeySequence("Ctrl+Z"), self, self.undoTurn)
        QShortcut(QKeySequence("Escape"), self, self._escape_active_mode)

        # ------------------------------------------------------------------
        # SETUP MAP PIXMAP, ACTORS, HEX GRID
        # ------------------------------------------------------------------
        map_path = self.myEncounter.mapImage or _DEFAULT_MAP
        pixmap = QPixmap(map_path)
        if pixmap.isNull():
            pixmap = QPixmap(_DEFAULT_MAP)
        self.map_view.setMapPixmap(pixmap)
        QTimer.singleShot(0, self.map_view.fit_map)

        for player in self.myEncounter.totalList:
            px = _get_actor_pixmap(player)
            self.map_view.addCharacterPixmap(px, player)

        num_vertical_grids = int(self.myEncounter.numHexes)
        map_rect = self.map_view.map_item.boundingRect()
        self.map_view.drawHexGrid(num_vertical_grids, map_rect)
        self._map_status.addPermanentWidget(QLabel(
            f"Density {num_vertical_grids}  ·  {len(self.map_view.hex_items):,} hexes"))
        self.map_view._map_obj_ref = getattr(self.myEncounter, 'map', None)

        self.undo_stack = deque(maxlen=20)
        self._turn_serial: int = 0    # increments on each saveTurnSnapshot()
        self._oldest_serial: int = 1  # serial of oldest entry in undo_stack

        # ------------------------------------------------------------------
        # DOCK: TURN ORDER (top)
        # ------------------------------------------------------------------
        self.turn_order_widget = TurnOrderWidget()
        turn_order_dock = QDockWidget("Turn Order", self)
        turn_order_dock.setObjectName("TurnOrderDock")
        turn_order_dock.setWidget(self.turn_order_widget)
        turn_order_dock.setAllowedAreas(Qt.AllDockWidgetAreas)
        turn_order_dock.setFeatures(
            QDockWidget.DockWidgetMovable |
            QDockWidget.DockWidgetFloatable |
            QDockWidget.DockWidgetClosable
        )
        self.addDockWidget(Qt.TopDockWidgetArea, turn_order_dock)
        turn_order_dock.setContextMenuPolicy(Qt.CustomContextMenu)
        turn_order_dock.customContextMenuRequested.connect(
            lambda pos: self._player_dock_menu(pos, turn_order_dock, "turn_order")
        )
        self._turn_order_dock_ref = turn_order_dock

        # ------------------------------------------------------------------
        # DOCK: TURN ACTION PANEL (right)
        # ------------------------------------------------------------------
        self.turn_action_panel = TurnActionPanel()
        self.turn_action_panel.set_encounter_active(False)  # disabled until encounter starts
        self.turn_action_panel.take_turn_button.clicked.connect(self.takeTurnButton)
        self.turn_action_panel.bonus_take_turn_button.clicked.connect(self.bonusTurnButton)
        self.turn_action_panel.move_input.clicked.connect(self.moveButton)
        self.turn_action_panel.endTurnButton.clicked.connect(self.endTurnButton)
        self.turn_action_panel.action_dropdown.currentTextChanged.connect(self.actionChanged)
        self.turn_action_panel.bonus_action_dropdown.currentTextChanged.connect(self.bonusActionChanged)
        self.turn_action_panel.select_target_button.clicked.connect(self.spellButton_pressed)
        self.turn_action_panel.select_bonus_target_button.clicked.connect(self.bonusSpellButton_pressed)
        self.turn_action_panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

        # Wrap in scroll area so Turn Actions dock scrolls when too small to show all controls
        _action_scroll = QScrollArea()
        _action_scroll.setWidget(self.turn_action_panel)
        _action_scroll.setWidgetResizable(True)
        _action_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        _action_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        _action_scroll.setStyleSheet("QScrollArea { border: none; }")

        action_dock = QDockWidget("Turn Actions", self)
        self._action_dock = action_dock
        action_dock.setObjectName("TurnActionsDock")
        # Keep End turn reachable even on a laptop with the actions scrolled.
        action_body = QWidget()
        action_layout = QVBoxLayout(action_body)
        action_layout.setContentsMargins(0, 0, 0, 0)
        action_layout.addWidget(_action_scroll, 1)
        action_layout.addWidget(self.turn_action_panel.endTurnButton)
        action_dock.setWidget(action_body)
        action_dock.setAllowedAreas(Qt.AllDockWidgetAreas)
        action_dock.setFeatures(
            QDockWidget.DockWidgetMovable |
            QDockWidget.DockWidgetFloatable |
            QDockWidget.DockWidgetClosable
        )
        action_dock.setMinimumWidth(340)
        self.addDockWidget(Qt.RightDockWidgetArea, action_dock)
        action_dock.setContextMenuPolicy(Qt.CustomContextMenu)
        action_dock.customContextMenuRequested.connect(
            lambda pos: self._player_dock_menu(pos, action_dock, "cur_turn")
        )

        # ------------------------------------------------------------------
        # DOCK: GAME LOG (bottom, full width)
        # ------------------------------------------------------------------
        self.game_log_widget = TurnLogWidget()
        self.game_log_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.turn_action_panel.turn_log = self.game_log_widget

        log_dock = QDockWidget("Game Log", self)
        log_dock.setObjectName("GameLogDock")
        log_dock.setWidget(self.game_log_widget)
        log_dock.setAllowedAreas(Qt.AllDockWidgetAreas)
        log_dock.setFeatures(
            QDockWidget.DockWidgetMovable |
            QDockWidget.DockWidgetFloatable |
            QDockWidget.DockWidgetClosable
        )
        log_dock.setMinimumWidth(226)
        self.addDockWidget(Qt.LeftDockWidgetArea, log_dock)
        self._log_dock = log_dock

        # ------------------------------------------------------------------
        # DOCK: PARTY HEALTH (top, split to the right of Turn Order)
        # ------------------------------------------------------------------
        self.party_health_widget = PartyHealthWidget()
        party_health_dock = QDockWidget("Party Health", self)
        party_health_dock.setObjectName("PartyHealthDock")
        party_health_dock.setWidget(self.party_health_widget)
        party_health_dock.setAllowedAreas(Qt.AllDockWidgetAreas)
        party_health_dock.setFeatures(
            QDockWidget.DockWidgetMovable |
            QDockWidget.DockWidgetFloatable |
            QDockWidget.DockWidgetClosable
        )
        party_health_dock.setMinimumWidth(220)
        # Place it in the top area, to the right of Turn Order
        self.addDockWidget(Qt.TopDockWidgetArea, party_health_dock)
        self.splitDockWidget(turn_order_dock, party_health_dock, Qt.Horizontal)
        # Right-click dock title -> "Show on Player Screen"
        party_health_dock.setContextMenuPolicy(Qt.CustomContextMenu)
        party_health_dock.customContextMenuRequested.connect(
            lambda pos: self._party_health_dock_menu(pos, party_health_dock)
        )
        self._party_health_dock = party_health_dock
        self._party_health_on_player = False
        self._turn_order_on_player = False
        self._cur_turn_on_player = False

        self.turnChoices = None
        self.turnChoice = None
        self.actor = None
        self._action_used = False
        self._bonus_action_used = False
        self._targeting_bonus = False   # True when "Select Bonus Target" mode is active
        self._bonus_choice = None       # The bonus action myAction object being targeted
        self._num_attacks = 1           # Number of attacks for current weapon action

        self._secondary_map_window = None   # SecondaryMapWindow instance

        # Previous-turn data keyed by actor ID: {actor_id: {from_idx, to_idx, serial}}
        self._turn_records: dict = {}
        self._current_actor_serial: int = 0  # serial of the currently-running turn

        # ------------------------------------------------------------------
        # VIEW MENU: toggle dock visibility
        # ------------------------------------------------------------------
        view_menu.addAction(turn_order_dock.toggleViewAction())
        view_menu.addAction(action_dock.toggleViewAction())
        view_menu.addAction(party_health_dock.toggleViewAction())
        view_menu.addAction(log_dock.toggleViewAction())
        # The map needs room during setup. Combat-only panels are available
        # through View and open automatically at initiative.
        action_dock.hide()
        log_dock.hide()
        if not self.myEncounter.totalList:
            for dock in (turn_order_dock, action_dock, party_health_dock, log_dock):
                dock.hide()

        # ------------------------------------------------------------------
        # DAMAGE TRACKER
        # ------------------------------------------------------------------
        self._damage_tracker: DamageTrackerDialog | None = None

        # ------------------------------------------------------------------
        # SIGNAL WIRING
        # ------------------------------------------------------------------
        self.controller.log_message.connect(self.turn_action_panel.log)
        self.controller.turn_changed.connect(self._on_turn_changed)
        self.controller.hp_changed.connect(self._on_hp_changed)
        self.controller.actor_died.connect(self._on_actor_died)
        self.controller.encounter_ended.connect(self._on_encounter_ended)
        self.controller.persistent_spell_created.connect(self._on_persistent_spell_created)
        self.controller.persistent_spell_ended.connect(self._on_persistent_spell_ended)
        self.controller.turn_changed.connect(self._refresh_damage_tracker)
        self.game_log_widget.undo_requested.connect(self._undo_to_serial)
        self.map_view.walls_changed.connect(self._on_walls_changed)
        self.map_view.fog_changed.connect(self._on_fog_changed)
        self.map_view.target_area_changed.connect(self._on_target_area_changed)

        self.controller.roll_provider_factory = self._make_roll_provider

        default_manual = {
            a.name for a in self.myEncounter.totalList
            if getattr(a, 'is_player', False)
        }
        self.controller.set_manual_actors(default_manual)

        # By default players are interactive (user controls actions); monsters are automated.
        default_interactive = {
            a.name for a in self.myEncounter.totalList
            if getattr(a, 'is_player', False)
        }
        self.controller.set_interactive_actors(default_interactive)
        # Also set on the encounter directly in case preCombat hasn't been called yet.
        self.myEncounter.interactive_actors = default_interactive

        # Wire prev-turn callbacks into the map view
        self.map_view._prev_turn_lookup = self._lookup_turn_record
        self.map_view._prev_turn_clear = self._clear_prev_turn_highlights
        self.map_view._prev_turn_log_highlight = self._highlight_log_entries

        self.testingTheory()

        self.TextScale = TextScale
        self.setAllFonts()


    # ------------------------------------------------------------------
    # SimController signal handlers
    # ------------------------------------------------------------------

    def _make_roll_provider(self, actor_name: str):
        """
        Return a callable suitable for engine.dice.set_roll_provider.
        Shows ManualRollDialog for each rollDice / rollSave call.
        """
        parent = self

        def provider(n: int, sides: int, context: str, actor_name=actor_name):
            dlg = ManualRollDialog(actor_name, context, n, sides, parent=parent)
            if dlg.exec_() == ManualRollDialog.Accepted:
                return dlg.get_rolls()
            return None  # fallback to random if user cancels

        return provider

    def openManualRollersDialog(self):
        """Open the Manual Rollers configuration dialog."""
        all_actors = list(self.myEncounter.totalList)
        dlg = ManualRollersDialog(all_actors, self.controller.manual_actors, parent=self)
        if dlg.exec_() == ManualRollersDialog.Accepted:
            self.controller.set_manual_actors(dlg.get_selected())

    def openManualActionsDialog(self):
        """Open the Manual Actions configuration dialog."""
        all_actors = list(self.myEncounter.totalList)
        dlg = ManualActionsDialog(all_actors, self.controller.interactive_actors, parent=self)
        if dlg.exec_() == ManualActionsDialog.Accepted:
            new_interactive = dlg.get_selected()
            self.controller.set_interactive_actors(new_interactive)
            self.myEncounter.interactive_actors = new_interactive

    def _open_damage_tracker(self):
        """Open (or bring to front) the non-modal damage tracker window."""
        party = [a for a in self.myEncounter.totalList if getattr(a, 'is_player', False)]
        if self._damage_tracker is None or not self._damage_tracker.isVisible():
            self._damage_tracker = DamageTrackerDialog(party, parent=self)
        self._damage_tracker.refresh()
        self._damage_tracker.show()
        self._damage_tracker.raise_()
        self._damage_tracker.activateWindow()

    def _refresh_damage_tracker(self, *_args):
        """Refresh the damage tracker if it is open."""
        if self._damage_tracker is not None and self._damage_tracker.isVisible():
            self._damage_tracker.refresh()

    def _on_turn_changed(self, actor):
        """Called by SimController.turn_changed signal when the active actor changes."""
        self.map_view.setCurTurn(actor)
        self.updateTurnOrder()
        # Sync concentration label to actual engine state
        self._refresh_concentration_label()

    # ------------------------------------------------------------------
    # Previous-turn tracking
    # ------------------------------------------------------------------

    def _actor_hex_idx(self, actor) -> int | None:
        """Return the current hex index of an actor on the map, or None."""
        coords = list(self.myEncounter.map.arrayCenters)
        for i, coord in enumerate(coords):
            if self.myEncounter.map.arrayCenters[coord] == actor:
                return i
        return None

    def _record_turn_start(self, actor):
        """Snapshot actor's hex position and current turn serial."""
        if actor is None:
            return
        idx = self._actor_hex_idx(actor)
        self._turn_records.setdefault(actor.actor_id, {})['from_idx'] = idx
        self._current_actor_serial = self._turn_serial

    def _record_turn_end(self, actor):
        """Record where actor ended up and which serial their turn used."""
        if actor is None:
            return
        idx = self._actor_hex_idx(actor)
        rec = self._turn_records.setdefault(actor.actor_id, {})
        rec['to_idx'] = idx
        rec['serial'] = self._current_actor_serial

    def _lookup_turn_record(self, actor) -> dict | None:
        """Return the stored turn record for an actor, or None if no data yet."""
        return self._turn_records.get(actor.actor_id)

    def _highlight_log_entries(self, record: dict):
        """Highlight the turn group for the given actor record."""
        serial = record.get('serial')
        if serial is not None:
            self.game_log_widget.highlight_group(serial)

    def _clear_prev_turn_highlights(self):
        """Clear both the log highlights and the map path highlight."""
        self.game_log_widget.clear_highlights()
        self.map_view.clear_prev_turn_path()

    def _on_actor_died(self, actor):
        """Called by SimController.actor_died signal."""
        self.turn_action_panel.log(f'{actor.name} has died!')
        self.party_health_widget.mark_dead(actor)
        if self._secondary_map_window is not None and self._secondary_map_window.isVisible():
            self._secondary_map_window.mark_actor_dead(actor)

    def _on_hp_changed(self, actor, current: int, maximum: int):
        """Called by SimController.hp_changed signal."""
        self.party_health_widget.update_actor(actor, current, maximum)
        if self._secondary_map_window is not None and self._secondary_map_window.isVisible():
            self._secondary_map_window.update_actor_health(actor, current, maximum)
        self._refresh_damage_tracker()

    def _party_health_dock_menu(self, pos, dock):
        """Right-click context menu on the Party Health dock title bar."""
        self._player_dock_menu(pos, dock, "party_health")

    def _player_dock_menu(self, pos, dock, widget_key: str):
        """Generic right-click 'Show on Player Screen' menu for any DM dock."""
        state_attr = {
            "party_health": "_party_health_on_player",
            "turn_order":   "_turn_order_on_player",
            "cur_turn":     "_cur_turn_on_player",
        }[widget_key]
        current = getattr(self, state_attr)
        lbl = "✅  Shown on Player Screen" if current else "📺  Show on Player Screen"
        menu = QMenu(self)
        act = menu.addAction(lbl)
        chosen = menu.exec_(dock.mapToGlobal(pos))
        if chosen != act:
            return
        setattr(self, state_attr, not current)
        new_val = getattr(self, state_attr)
        win = self._secondary_map_window
        if win is None or not win.isVisible():
            return
        if widget_key == "party_health":
            win.set_party_health_visible(list(self.myEncounter.totalList), new_val)
        elif widget_key == "turn_order":
            win.set_turn_order_visible(new_val)
        elif widget_key == "cur_turn":
            win.set_current_turn_visible(new_val)
            if new_val:
                actor = self._get_current_actor()
                if actor:
                    win.update_current_turn(actor)

    def _get_current_actor(self):
        """Return the actor whose turn it currently is, or None."""
        enc = self.myEncounter
        try:
            return list(enc.sortedInitList)[enc.curTurn % len(enc.sortedInitList)]
        except Exception:
            return None

    def _on_encounter_ended(self, winner):
        """Called by SimController.encounter_ended signal."""
        self.turn_action_panel.log(f'--- Encounter over! {winner} wins! ---')
        self.start_button.setEnabled(False)
        self.turn_action_panel.set_encounter_active(False)
        self._refresh_damage_tracker()

        if winner == 'Party':
            title = "Victory! 🎉"
            msg = "The party has defeated all enemies!\n\nCombat has ended."
            self._map_status.showMessage("🎉 Victory! The party has won the encounter.")
        else:
            title = "Defeat! 💀"
            msg = "The party has fallen!\n\nCombat has ended."
            self._map_status.showMessage("💀 Defeat! The party has fallen.")

        from PyQt5.QtWidgets import QMessageBox
        dlg = QMessageBox(self)
        dlg.setWindowTitle(title)
        dlg.setText(msg)
        dlg.setIcon(QMessageBox.Information)
        dlg.exec_()

    def _build_environment_menu(self):
        menu = self.menuBar().addMenu('Environment')
        self.environment_menu = menu
        light = menu.addMenu('Lighting')
        group = QActionGroup(light)
        self.light_options = {}
        for level in environment.LIGHTS:
            action = light.addAction(level)
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _, value=level: self._set_environment('light', value))
            self.light_options[level] = action
        self.environment_options = {}
        for key, label in [('flight', 'Allow flight'), ('lair', 'Enemies in their lair')]:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.triggered.connect(lambda checked, k=key: self._set_environment(k, checked))
            self.environment_options[key] = action
        menu.addSeparator()
        group = QActionGroup(menu)
        self.brush_options = {}
        for name in ('Stop painting', *environment.TILES, 'Erase'):
            action = menu.addAction(name)
            action.setCheckable(True)
            group.addAction(action)
            action.triggered.connect(lambda _, value=name: self._terrain_mode(value))
            self.brush_options[name] = action

    def _set_environment(self, key, value):
        self.myEncounter.map.environment[key] = value
        self._map_status.showMessage(f'{key.title()} · {value}', 3000)

    def _terrain_mode(self, name='Stop painting'):
        self.brush_options[name].setChecked(True)
        if name == 'Stop painting':
            if self.map_view.terrain_brush:
                self.map_view.terrain_brush = None
                self.map_view.unsetCursor()
                self._map_status.clearMessage()
            return
        self._escape_active_mode()
        self.brush_options[name].setChecked(True)
        self.map_view.terrain_brush = name
        self.map_view.setCursor(Qt.CrossCursor)
        self._map_status.showMessage(f'{name} · Click or drag to paint · Right-click to erase · Esc to finish')

    def _escape_active_mode(self):
        """Escape key: deactivate any active map mode."""
        self._terrain_mode()
        if self.wall_button.isChecked():
            self.wall_button.setChecked(False)
            self._toggle_wall_mode(False)
        elif self.fog_button.isChecked():
            self.fog_button.setChecked(False)
            self._toggle_fog_mode(False)
        elif self.distance_button.isChecked():
            self.distance_button.setChecked(False)
            self._toggle_distance_mode(False)

    def _toggle_wall_mode(self, checked: bool):
        """Enable or disable wall-placement mode on the map view."""
        if checked:
            self._terrain_mode()
            # Deactivate distance mode if active
            self.distance_button.setChecked(False)
            self.map_view.set_distance_mode(False)
            # Deactivate fog mode if active
            self.fog_button.setChecked(False)
            self.map_view.fog_mode = False
            self.map_view.show_fog_toolbar(False)
        self.map_view.wall_mode = checked
        if checked:
            self.map_view.setCursor(Qt.CrossCursor)
            # Reset to Create mode each time wall mode is activated
            self.map_view._wall_mode_create()
            self._map_status.showMessage("Wall Mode — left-click/drag to place walls · right-click for options · Esc to exit")
        else:
            self.map_view.unsetCursor()
            self._map_status.showMessage("Wall mode deactivated", 3000)
        self.map_view.show_wall_toolbar(checked)

    def _toggle_distance_mode(self, checked: bool):
        """Enable or disable distance-measurement mode on the map view."""
        if checked:
            self._terrain_mode()
            # Deactivate wall mode if active
            self.wall_button.setChecked(False)
            self.map_view.wall_mode = False
            self.map_view.show_wall_toolbar(False)
            self.map_view.unsetCursor()
            # Deactivate fog mode if active
            self.fog_button.setChecked(False)
            self.map_view.fog_mode = False
            self.map_view.show_fog_toolbar(False)
            # Deactivate spell targeting too
            self._set_target_mode(False)
            self._map_status.showMessage("Distance Mode — click a start hex, then an end hex to measure · Esc to exit")
        else:
            self._map_status.showMessage("Distance mode deactivated", 3000)
        self.map_view.set_distance_mode(checked)

    def _toggle_fog_mode(self, checked: bool):
        """Enable or disable fog-of-war painting mode."""
        if checked:
            self._terrain_mode()
            # Deactivate wall mode if active
            self.wall_button.setChecked(False)
            self.map_view.wall_mode = False
            self.map_view.show_wall_toolbar(False)
            # Deactivate distance mode if active
            self.distance_button.setChecked(False)
            self.map_view.set_distance_mode(False)
            # Deactivate spell targeting too
            self._set_target_mode(False)
        self.map_view.fog_mode = checked
        if checked:
            self.map_view.setCursor(Qt.CrossCursor)
            self.map_view._fog_mode_create()
            self._map_status.showMessage("Fog Mode — left-click/drag to paint fog · right-click to erase · Esc to exit")
        else:
            self.map_view.unsetCursor()
            self._map_status.showMessage("Fog mode deactivated", 3000)
        self.map_view.show_fog_toolbar(checked)

    def _toggle_player_view(self, checked: bool):
        """Open or close the secondary read-only player map window."""
        if checked:
            if self._secondary_map_window is None or not self._secondary_map_window.isVisible():
                self._secondary_map_window = SecondaryMapWindow(
                    self.map_view.scene,
                    self.map_view.hex_items,
                    self.map_view._fog_indices,
                    parent=None,
                )
                self._secondary_map_window.setAttribute(Qt.WA_DeleteOnClose, True)
                self._secondary_map_window.installEventFilter(self)
                # Move to second screen if available
                screens = QApplication.screens()
                if len(screens) > 1:
                    geom = screens[1].geometry()
                    self._secondary_map_window.setGeometry(geom)
                    self._secondary_map_window.showMaximized()
                else:
                    self._secondary_map_window.show()
                # Restore previously-toggled player screen widgets
                if self._party_health_on_player:
                    actors = list(self.myEncounter.totalList)
                    self._secondary_map_window.set_party_health_visible(actors, True)
                if self._turn_order_on_player:
                    self._secondary_map_window.set_turn_order_visible(True)
                if self._cur_turn_on_player:
                    self._secondary_map_window.set_current_turn_visible(True)
                    actor = self._get_current_actor()
                    if actor:
                        self._secondary_map_window.update_current_turn(actor)
            else:
                self._secondary_map_window.raise_()
                self._secondary_map_window.activateWindow()
        else:
            if self._secondary_map_window is not None:
                self._secondary_map_window.close()
                self._secondary_map_window = None

    def _on_fog_changed(self, fog_indices: set):
        """Relay fog changes to the player view if it's open."""
        if self._secondary_map_window is not None and self._secondary_map_window.isVisible():
            self._secondary_map_window.update_fog(fog_indices)

    def _on_target_area_changed(self, target_indices: set):
        """Relay targeting highlight to the player view if it's open."""
        if self._secondary_map_window is not None and self._secondary_map_window.isVisible():
            self._secondary_map_window.update_target_highlight(target_indices)

    def _restore_wall_visuals(self, map_obj):
        """Sync model wall coord-tuples → view _wall_indices and repaint wall hexes.

        Called after loading a saved encounter so the painted wall colours are
        restored to match the pickled map.walls set.
        """
        self.map_view._wall_hex_colors = {}
        if not self.map_view.hex_centers_base or not map_obj.walls:
            return
        if not hasattr(map_obj, '_coord_idx'):
            return

        wall_data = getattr(map_obj, 'wall_data', {})
        view_indices = set()
        for coord in map_obj.walls:
            try:
                idx = map_obj.convertToViewerCoords(coord)
                if idx < len(self.map_view.hex_items):
                    view_indices.add(idx)
            except (KeyError, IndexError):
                pass

        self.map_view._wall_indices = view_indices
        if view_indices:
            # Apply per-wall custom colors if available
            default_wall_fill = self.map_view.wallFill
            for coord in map_obj.walls:
                try:
                    idx = map_obj.convertToViewerCoords(coord)
                except (KeyError, IndexError):
                    continue
                data = wall_data.get(coord, {})
                color_str = data.get('color', None)
                if color_str and color_str != '#707070':
                    fill = QColor(color_str)
                    fill.setAlpha(220)
                    self.map_view._wall_hex_colors[idx] = fill
                    self.map_view.setHexColors(fill, [idx])
                else:
                    self.map_view.setHexColors(default_wall_fill, [idx])

    def _on_walls_changed(self, wall_indices: set):
        """Sync wall indices from the view into the engine map.

        Both drawHexGrid (view) and defineArrayGrid (model) traverse the hex grid
        in identical row-major order, so view index i corresponds to model
        _coord_list[i] directly — no pixel-math conversion required.
        """
        if self.myEncounter.map is None:
            return
        if not self.map_view.hex_centers_base:
            return
        map_obj = self.myEncounter.map
        if not hasattr(map_obj, '_coord_list') or not map_obj._coord_list:
            return

        new_coords = set()
        for i in wall_indices:
            if i < len(map_obj._coord_list):
                new_coords.add(map_obj._coord_list[i])

        # Add wall_data defaults for newly-added walls
        if not hasattr(map_obj, 'wall_data'):
            map_obj.wall_data = {}
        for coord in new_coords - map_obj.walls:
            if coord not in map_obj.wall_data:
                map_obj.wall_data[coord] = {
                    'hp': None, 'ac': None,
                    'color': '#707070', 'destructible': False
                }
        # Clean wall_data for removed walls
        for coord in map_obj.walls - new_coords:
            map_obj.wall_data.pop(coord, None)

        map_obj.walls = new_coords

    def _on_persistent_spell_created(self, ps):
        """Paint and track a new persistent spell zone on the map."""
        self.map_view.add_persistent_zone(ps.spell_name, ps.affected_hex_indices)
        self.turn_action_panel.set_concentration(ps.caster.name, ps.spell_name)

    def _on_persistent_spell_ended(self, ps):
        """Remove the zone and clear concentration label."""
        self.map_view.remove_persistent_zone(ps.spell_name)
        self._refresh_concentration_label()

    def _refresh_concentration_label(self):
        """Sync the concentration label to actual engine state — clears if no one is concentrating."""
        if not hasattr(self.myEncounter, 'map') or self.myEncounter.map is None:
            return
        active_zones = getattr(self.myEncounter.map, 'persistent_spells', [])
        if active_zones:
            ps = active_zones[0]  # show the first active concentration spell
            self.turn_action_panel.set_concentration(ps.caster.name, ps.spell_name)
        else:
            self.turn_action_panel.clear_concentration()

    def _rebuild_persistent_zones(self):
        """Clear all GUI persistent-zone state and repaint from the engine's source of truth.

        Called after undo (or any full encounter restore) so the coloured hex zones
        and concentration label always match map.persistent_spells.
        """
        # Wipe every zone the GUI currently knows about
        for spell_name in list(self.map_view._persistent_zones.keys()):
            self.map_view.remove_persistent_zone(spell_name)

        # Repaint from what the engine actually has
        active_zones = getattr(self.myEncounter.map, 'persistent_spells', [])
        for ps in active_zones:
            self.map_view.add_persistent_zone(ps.spell_name, ps.affected_hex_indices)

        if getattr(self.myEncounter.map, 'hazards', None):
            from engine.battlefield import sync_overlays
            self.myEncounter.map.zonesChanged = True
            sync_overlays(self.myEncounter.map, self.map_view)
        # Sync the concentration label
        self._refresh_concentration_label()

    # ------------------------------------------------------------------

    def _set_preparation(self, preparing):
        if self.map_view._pre_encounter and not preparing:
            self._action_dock.show()
            self._log_dock.show()
        self._terrain_mode()
        self.environment_menu.setEnabled(preparing)
        grid = self.myEncounter.map
        self.light_options[grid.environment['light']].setChecked(True)
        for key, action in self.environment_options.items():
            action.setChecked(grid.environment[key])
        self.map_view._pre_encounter = preparing
        self.save_layout_action.setEnabled(preparing)
        self.load_layout_action.setEnabled(preparing)
        grid = self.myEncounter.map
        ready = bool(grid.party and grid.enemy)
        self.simulate_layout_action.setEnabled(preparing and ready)
        self.start_button.setVisible(preparing)
        self.start_button.setEnabled(preparing and ready)
        if preparing and not ready:
            self.start_button.setText("Preparation only · File → Save Layout")
            self._map_status.showMessage("Add a party and enemies in the builder to start combat.")

    def _layout_key(self):
        enc = self.myEncounter
        return [pathlib.Path(enc.mapImage or _DEFAULT_MAP).name,
                int(enc.numHexes), len(enc.map._coord_list)]

    def _layout_data(self):
        """A layout stores terrain and starting slots, never combatant statistics."""
        from engine.size_utils import get_actor_anchor_index
        grid = self.myEncounter.map
        return {
            'version': 1,
            'map': self._layout_key(),
            'environment': environment.dump(grid),
            'fog': sorted(self.map_view._fog_indices),
            'walls': [[grid._coord_idx[c], grid.wall_data.get(c, {})] for c in sorted(grid.walls)],
            'slots': {
                side: {a.name: get_actor_anchor_index(a, grid) for a in getattr(grid, side)}
                for side in ('party', 'enemy')
            },
        }

    def _save_layout(self):
        from app_paths import atomic_write
        from PyQt5.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Save Layout", "", "Map layout (*.layout.json)")
        if path:
            try:
                atomic_write(pathlib.Path(path), json.dumps(self._layout_data(), indent=2).encode())
                self._map_status.showMessage("Layout saved. Use File → Load Layout on the same map and grid.")
            except OSError as exc:
                QMessageBox.warning(self, "Cannot save layout", str(exc))

    def _load_layout(self):
        from PyQt5.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Load Layout", "", "Map layout (*.json)")
        if path:
            try:
                data = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
                if QMessageBox.question(self, "Load Layout",
                        "Replace current walls, fog and starting positions? Your roster will stay the same.",
                        QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) == QMessageBox.Yes:
                    self._apply_layout(data)
                    self._map_status.showMessage("Layout loaded. Check starting positions before combat.")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                QMessageBox.warning(self, "Cannot load layout", str(exc))

    def _apply_layout(self, data):
        """Stage placement on a detached copy so a bad layout cannot damage the draft."""
        from engine.size_utils import compute_footprint, get_size_cat, get_actor_anchor
        from itertools import chain
        if not self.map_view._pre_encounter:
            raise ValueError("Load layouts before combat.")
        if data['version'] != 1 or data['map'] != self._layout_key():
            raise ValueError("Open the same map with the same grid size as the saved layout.")
        state = self._capture_session()
        grid = state['encounter'].map
        coords = grid._coord_list

        def checked(i):
            if type(i) is not int or not 0 <= i < len(coords):
                raise ValueError("A saved hex is outside this grid.")
            return i

        environment.load(grid, data.get('environment', {}))
        state['fog_indices'] = {checked(i) for i in data['fog']}
        grid.wall_data = {}
        for i, wall in data['walls']:
            if (not isinstance(wall, dict)
                    or not isinstance(wall.get('color', ''), str)
                    or not QColor(wall.get('color', '#707070')).isValid()
                    or type(wall.get('destructible', False)) is not bool
                    or any(wall.get(k) is not None and type(wall[k]) is not int for k in ('hp', 'ac'))):
                raise ValueError("Invalid wall properties.")
            grid.wall_data[coords[checked(i)]] = wall
        grid.walls = set(grid.wall_data)
        blocked = set(grid.walls)
        assignments = []
        for side in ('party', 'enemy'):
            slots = {name: coords[checked(i)] for name, i in data['slots'][side].items()}
            actors = getattr(grid, side)
            # Reserve matching names before assigning remaining slots to new actors.
            for actor in sorted(actors, key=lambda a: a.name not in slots):
                preferred = slots.pop(actor.name, None)
                if preferred is None and slots:
                    preferred = slots.pop(next(iter(slots)))
                assignments.append((actor, preferred, get_actor_anchor(actor, grid)))

        grid.arrayCenters = dict.fromkeys(coords, '')
        for actor, preferred, original in assignments:
            size = get_size_cat(actor)
            for anchor in chain((preferred, original), coords):
                if anchor is None or anchor in blocked:
                    continue
                footprint = compute_footprint(anchor, size, grid)
                if blocked.isdisjoint(footprint):
                    blocked.update(footprint)
                    actor._anchor_coord = anchor
                    for c in footprint:
                        grid.arrayCenters[c] = actor
                    break
            else:
                raise ValueError(f"No free space for {actor.name}.")
        self._restore_session(state)

    def _capture_session(self):
        """Copy gameplay data without detaching the running widget, even on failure."""
        enc = self.myEncounter
        memo = {id(ref): None for ref in (
            enc.graphicsViewer, enc.map.graphicsViewer, enc.map.combatLog
        ) if ref is not None}
        panel = self.turn_action_panel
        return copy.deepcopy({
            'save_version': 2,
            'encounter': enc,
            'turn_serial': self._turn_serial,
            'oldest_serial': self._oldest_serial,
            'encounter_started': not self.map_view._pre_encounter,
            'fog_indices': self.map_view._fog_indices,
            'manual_actors': self.controller.manual_actors,
            'turn_records': self._turn_records,
            'choices': self.turnChoices,
            'choice': self.turnChoice,
            'bonus_choice': self._bonus_choice,
            'target_label': panel.targets_label.text(),
            'action_name': panel.action_dropdown.currentText(),
            'bonus_name': panel.bonus_action_dropdown.currentText(),
        }, memo)

    def saveEncounter(self):
        """Keep the legacy pickle envelope, with optional UI fields for newer saves."""
        if getattr(self.myEncounter, '_turn_removed', False):
            QMessageBox.information(self, "Finish turn",
                                    "The active combatant has fallen. End the turn before saving.")
            return
        from PyQt5.QtWidgets import QFileDialog
        from app_paths import atomic_write
        filepath, _ = QFileDialog.getSaveFileName(
            self, "Save Encounter", "", "DMSim Save (*.dmsave);;All Files (*)"
        )
        if not filepath:
            return
        try:
            atomic_write(pathlib.Path(filepath), pickle.dumps(self._capture_session()))
            self.turn_action_panel.log(f'💾 Encounter saved to {pathlib.Path(filepath).name}')
        except Exception as e:
            QMessageBox.critical(self, "Save Failed", f"Could not save encounter:\n{e}")

    def restore_from_save(self, save_data: dict):
        self.undo_stack.clear()
        self._restore_session(save_data)
        # Disk saves have no undo history. The first undo returns to the resume point.
        if save_data.get('encounter_started', True) and self.actor is not None:
            self.saveTurnSnapshot()

    def _restore_session(self, state):
        enc = state['encounter']
        view, panel = self.map_view, self.turn_action_panel
        self._set_target_mode(False)
        enc.graphicsViewer = enc.map.graphicsViewer = view
        enc.map.combatLog = panel.log
        self.myEncounter = self.controller.encounter = view.encounter = enc
        view._map_obj_ref = enc.map
        self.controller.set_interactive_actors(getattr(enc, 'interactive_actors',
                                                       self.controller.interactive_actors))
        self.controller.set_manual_actors(state.get('manual_actors', self.controller.manual_actors))
        self._turn_records = state.get('turn_records', {})
        self._turn_serial = state.get('turn_serial', 1)
        self._current_actor_serial = self._turn_serial
        self.game_log_widget.prepare_serial(self._turn_serial)
        for idx in list(view._fog_dm_items):
            view._remove_fog_hex(idx)
        for idx in state.get('fog_indices', ()):
            if idx >= 0:
                view._add_fog_hex(idx)
        view.fog_changed.emit(set(view._fog_indices))
        view.loadFromEncounter(enc)
        view.setHexColors(view.defaultFill, range(len(view.hex_items)))
        view.setHexColors(view.defaultFill, list(view._wall_indices))
        view._wall_indices.clear()
        self._restore_wall_visuals(enc.map)
        self.updateTurnOrder()
        self.party_health_widget.populate(list(enc.totalList))
        if self._secondary_map_window is not None and self._party_health_on_player:
            self._secondary_map_window.set_party_health_visible(list(enc.totalList), True)
        self._rebuild_persistent_zones()
        started = state.get('encounter_started', True)
        self._set_preparation(not started)
        panel.set_encounter_active(False)
        self.actor = None
        if not started or not enc.map.party or not enc.map.enemy:
            return

        # Repaint the already-entered turn. calcTurn would advance automated turns,
        # refresh actions and apply hazards a second time.
        self.actor = list(enc.sortedInitList)[enc.curTurn]
        self.turnChoices, self.turnChoice = state.get('choices'), state.get('choice')
        if self.turnChoice is None:
            # Legacy saves did not include the current action list. The engine's
            # suggestion builder resets reactions, so run it on an isolated copy.
            from engine.combat import takeTurn
            shadow = self._capture_session()['encounter']
            shadow.map.graphicsViewer = view
            actor = list(shadow.sortedInitList)[shadow.curTurn]
            if 'deathSaves' in getattr(actor, 'status', ()):
                return
            turns = takeTurn(actor, shadow.map, interactive=True)
            if turns is None:
                return
            self.turnChoices, self.turnChoice = turns[2:]
        panel.log(f'Current Turn:{enc.curTurn}\n\t{self.actor.name}')
        panel.set_encounter_active(True)
        view.setCurTurn(self.actor)
        # Rebuilding the drop-down emits actionChanged, which normally clears
        # in-progress selections. Preserve any targets picked before the save.
        targets = self.turnChoice.targets
        aim = getattr(self.turnChoice, "castCoord", None)
        panel.update_turn_panel(self.actor, self.turnChoices, self.turnChoice)
        panel.buildSpellSlots(self.actor)
        for combo, key in ((panel.action_dropdown, 'action_name'),
                           (panel.bonus_action_dropdown, 'bonus_name')):
            if state.get(key):
                combo.setCurrentText(state[key])
        self.turnChoice.targets = targets
        self.turnChoice.castCoord = aim
        panel.targets_label.setText(state.get('target_label', ', '.join(map(str, targets))))
        self._bonus_choice = state.get('bonus_choice')
        self._action_used = not getattr(self.actor, 'hasAction', True)
        self._bonus_action_used = not getattr(self.actor, 'hasBonusAction', True)
        if self._action_used:
            panel.take_turn_button.setEnabled(False)
            panel.action_dropdown.setEnabled(False)
        if self._bonus_action_used:
            panel.bonus_take_turn_button.setEnabled(False)
            panel.bonus_action_dropdown.setEnabled(False)
        self._apply_one_spell_rule()
        self._refresh_concentration_label()
        view.setCurMoveCoords(calcMoveHexes(self.actor, enc.map))

    def _prepare_turn_log(self):
        self._turn_serial += 1
        self.game_log_widget.prepare_serial(self._turn_serial)

    def saveTurnSnapshot(self):
        """Capture after automatic effects resolve, before player input."""
        self.undo_stack.append(self._capture_session())
        self._oldest_serial = self.undo_stack[0]['turn_serial']
        self.game_log_widget.set_oldest_accessible(self._oldest_serial)

    def undoTurn(self):
        if self.undo_stack:
            self._restore_snapshot(self.undo_stack[-1]['turn_serial'])

    def _undo_to_serial(self, serial: int):
        if not any(s['turn_serial'] == serial for s in self.undo_stack):
            return
        reply = QMessageBox.warning(
            self,
            "Set to Current Turn",
            "Restore this turn's checkpoint and remove later log entries? "
            "This cannot be undone.",
            QMessageBox.Yes | QMessageBox.Cancel,
            QMessageBox.Cancel,
        )
        if reply == QMessageBox.Yes:
            self._restore_snapshot(serial)

    def _restore_snapshot(self, serial):
        while self.undo_stack[-1]['turn_serial'] > serial:
            self.undo_stack.pop()
        self.game_log_widget.truncate_after_serial(serial)
        self._restore_session(self.undo_stack.pop())
        if not self.undo_stack:
            self._oldest_serial = serial + 1
            self.game_log_widget.set_oldest_accessible(self._oldest_serial)


    def closeEvent(self, event):
        if self._secondary_map_window is not None:
            self._secondary_map_window.close()
        super().closeEvent(event)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Close and obj is getattr(self, '_secondary_map_window', None):
            self.player_view_button.setChecked(False)
            self._secondary_map_window = None
        if event.type() == QEvent.Wheel:
            if QApplication.keyboardModifiers() & Qt.ControlModifier:
                delta = event.angleDelta().y()

                if delta > 0:
                    self.TextScale.increase()
                else:
                    self.TextScale.decrease()

                self.applyTextScale()
                return True  # stop normal scrolling

        return super().eventFilter(obj, event)

    def applyTextScale(self):
        # Turn order widget
        self.turn_order_widget.applyFonts(self.TextScale)
        
        # Turn action panel
        self.turn_action_panel.applyFonts(self.TextScale)

        # Rebuild dynamic widgets
        if self.actor:
            self.turn_action_panel.buildSpellSlots(self.actor)

        # Buttons above map
        set_font(self.map_toolbar, self.TextScale.size(self.TextScale.SM))

    def setAllFonts(self):
        self.turn_order_widget.applyFonts(self.TextScale)
        self.turn_action_panel.applyFonts(self.TextScale)

        
    def updateTurnOrder(self):
        encounter = self.myEncounter
        turnOrder = list(encounter.sortedInitList)
        if not turnOrder:
            return
        curTurn = encounter.curTurn

        pixmaps = []
        for i in range(6): # hard set to five for now but this should be length of turn indicator
            player = turnOrder[curTurn]
            pixmap = _get_actor_pixmap(player)

            if i == 0:
                lbl = self.turn_order_widget.current_icon
            else:
                lbl = self.turn_order_widget.next_icons[i-1]

            scaled = pixmap.scaled(
                lbl.width(),
                lbl.height(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation
            )
            lbl.setToolTip(player.name)
            caption = self.turn_order_widget.captions[i]
            caption.setText(caption.fontMetrics().elidedText(player.name, Qt.ElideMiddle, caption.width()))
            caption.setToolTip(player.name)
            lbl.setPixmap(scaled)
            pixmaps.append(scaled)
            curTurn += 1
            if curTurn + 1 > len(turnOrder):
                curTurn = 0

        # Relay to player screen if the widgets are visible there
        win = self._secondary_map_window
        if win is not None and win.isVisible():
            if self._turn_order_on_player:
                win.update_turn_order(pixmaps)
            if self._cur_turn_on_player:
                win.update_current_turn(self._get_current_actor())



    def updateTargets(self, affectedHexes):
        coords = list(self.myEncounter.map.arrayCenters)
        arrayCenters = self.myEncounter.map.arrayCenters

        # All area coords (occupied or not) — used for persistent zone coverage
        all_area_coords = [coords[ind] for ind in affectedHexes if 0 <= ind < len(coords)]

        targetsHit = [
            coords[ind] for ind in affectedHexes
            if 0 <= ind < len(coords)
            and arrayCenters[coords[ind]] != ''
            and arrayCenters[coords[ind]] is not self.actor
        ]
        # Deduplicate: multi-hex actors occupy multiple coords; keep only anchor coord per actor
        seen_actors: set = set()
        deduped: list = []
        for coord in targetsHit:
            occupant = arrayCenters[coord]
            if id(occupant) not in seen_actors:
                seen_actors.add(id(occupant))
                deduped.append(coord)
        targetsHit = deduped

        if not targetsHit and not all_area_coords:
            self.turn_action_panel.log("⚠️ No valid targets in selection — try a different hex.")
            self._set_target_mode(False)
            return

        if self.map_view.spellAreaType == 'special':
            from engine.special import targets_for
            grid = self.myEncounter.map
            choice = self._bonus_choice if self._targeting_bonus else self.turnChoice
            choice.castCoord = self.map_view.special_aim
            selected = targets_for(self.actor, grid, self.map_view.special_spec, choice.castCoord)
            targetsHit = [coords[get_actor_anchor_index(t, grid)] for t in selected]
        targetNames = [arrayCenters[coord].name for coord in targetsHit]
        placement = self.map_view.spellAreaType == 'special' and self.map_view.special_spec.get('field')
        targetString = ', '.join(targetNames) if targetNames else '(no actors hit — miss)'
        if placement:
            targetString = f'Location {self.map_view.special_aim}'

        if self._targeting_bonus:
            # Write targets onto the bonus action choice object
            if self._bonus_choice is not None:
                if self._bonus_choice.type == 'bonus' and all_area_coords:
                    self._bonus_choice.castCoord = all_area_coords[0]
                self._bonus_choice.targets = targetsHit
                self._bonus_choice.area_coords = all_area_coords
            self.turn_action_panel.bonus_targets_label.setText(targetString)
            if not targetsHit and not placement and getattr(self._bonus_choice, "type", None) != "bonus":
                self.turn_action_panel.log("⚔️ No actors at bonus target location — action will miss.")
            self._set_target_mode(False)
        else:
            if self._num_attacks > 1:
                # One click fills one attack slot. Deduplication only applies
                # within a single selection, never across separate attacks.
                if not targetsHit:
                    self._map_status.showMessage("Choose a creature for this attack.", 3000)
                    return
                existing = list(self.turnChoice.targets or [])
                if len(existing) >= self._num_attacks:
                    existing.clear()  # Select Target was reopened to retarget.
                existing.append(targetsHit[0])
                self.turnChoice.targets = existing
                self.turnChoice.area_coords = all_area_coords

                # Build a per-attack label showing progress
                ac = self.myEncounter.map.arrayCenters
                assigned = [ac[c].name for c in existing if ac.get(c, '') != '']
                parts = []
                for idx in range(self._num_attacks):
                    if idx < len(assigned):
                        parts.append(f"Attack {idx + 1}: {assigned[idx]}")
                    else:
                        parts.append(f"Attack {idx + 1}: select a target")
                self.turn_action_panel.targets_label.setText('\n'.join(parts))

                if len(existing) < self._num_attacks:
                    # More attacks need targets — keep targeting mode on
                    self.map_view.spellAreaCheck = True
                    self.turn_action_panel.select_target_button.setChecked(True)
                    self._map_status.showMessage(
                        f"Attack {len(existing) + 1} of {self._num_attacks} · Click the same creature or another target.",
                        5000)
                    return  # don't deactivate yet
                self._map_status.clearMessage()
            else:
                self.turnChoice.targets = targetsHit
                self.turnChoice.area_coords = all_area_coords
                self.turn_action_panel.targets_label.setText(targetString)
                if not targetsHit and not placement:
                    self.turn_action_panel.log("⚔️ No actors at target location — action will miss.")

            # Targeting mode complete — deactivate the button
            self._set_target_mode(False)

    def actionChanged(self):
        action = self.turn_action_panel.action_dropdown.currentText()
        if action == 'dash':
            self.turn_action_panel.move_input.setEnabled(False)
        else:
            self.turn_action_panel.move_input.setEnabled(True)

        # The suggested action can differ from the weapon selected in the UI.
        # Extra Attack applies only to weapons, never to area spells.
        if (self.actor is not None and getattr(self.actor, 'is_player', False)
                and any(w.name == action for w in self.actor.weaponList)):
            self._num_attacks = 1 + getattr(self.actor, 'twoAttacks', 0)
        elif self.actor and action in getattr(self.actor, 'attackSequences', {}):
            self._num_attacks = len(self.actor.attackSequences[action])
        else:
            self._num_attacks = 1

        # Clear any previously accumulated targets when the action changes
        if self.turnChoice is not None:
            self.turnChoice.targets = []
            self.turnChoice.castCoord = None
        self.turn_action_panel.targets_label.setText("")

        # Configure target params for the new action and auto-activate targeting
        self._setup_target_params()
        self._set_target_mode(True)

    def _set_target_mode(self, active: bool, bonus: bool = False):
        """Turn targeting mode on or off and sync the button state."""
        self.map_view.spellAreaCheck = True if active else False
        self._targeting_bonus = bonus if active else False
        self.turn_action_panel.select_target_button.setChecked(active and not bonus)
        self.turn_action_panel.select_bonus_target_button.setChecked(active and bonus)
        if not active:
            # Clear targeting highlight on the player view
            self.map_view.target_area_changed.emit(set())

    def spellButton_pressed(self):
        if self.map_view.curActor is None:
            return
        # Toggle targeting mode (for main action)
        currently_on = bool(self.map_view.spellAreaCheck) and not self._targeting_bonus
        self._setup_target_params()
        self._set_target_mode(not currently_on, bonus=False)

    def bonusSpellButton_pressed(self):
        """Enter target-selection mode for the bonus action."""
        if self.map_view.curActor is None:
            return
        currAction = self.turn_action_panel.bonus_action_dropdown.currentText()
        if not currAction or currAction == '—':
            return
        # Toggle bonus targeting mode
        currently_on = bool(self.map_view.spellAreaCheck) and self._targeting_bonus
        self._setup_bonus_target_params(currAction)
        self._set_target_mode(not currently_on, bonus=True)

    def _setup_bonus_target_params(self, action_name: str):
        """Configure map-view area parameters for the selected bonus action."""
        actor = self.map_view.curActor
        if actor is None:
            return

        self.map_view.spellAreaType = None
        self.map_view.spellRange = None
        self.map_view.spellDistance = None
        self.map_view.spell_centers = []
        self.map_view.spell_tree = None
        self.map_view.spell_index = []

        spell_data = None
        if action_name in getattr(actor, 'specialActions', {}):
            self.map_view.spellAreaType = 'special'
            self.map_view.special_spec = actor.specialActions[action_name]
            self.map_view.special_aim = None
        elif action_name in actor.spells:
            raw = actor.spells[action_name]
            spell_data = raw[1] if isinstance(raw, list) else raw

        if spell_data is not None:
            area = spell_data.get('area', '')
            if 'cone' in area:
                self.map_view.spellAreaType = 'cone'
                self.map_view.spellDistance = int(int(re.findall(r'\d+', area)[0]) / 5)
            elif 'sphere' in area:
                self.map_view.spellAreaType = 'sphere'
                self.map_view.spellRange = int(int(re.findall(r'\d+', spell_data['range'])[0]) / 5)
                self.map_view.spellDistance = int(int(re.findall(r'\d+', area)[0]) / 5)
                self.map_view.calcSpellLimit(self.map_view.spellRange)
            elif 'line' in area:
                self.map_view.spellAreaType = 'line'
                self.map_view.spellDistance = int(int(re.findall(r'\d+', area)[0]) / 5)
            elif 'square' in area:
                self.map_view.spellAreaType = 'square'
                self.map_view.spellRange = int(int(re.findall(r'\d+', spell_data['range'])[0]) / 5)
                self.map_view.spellDistance = int(int(re.findall(r'\d+', area)[0]) / 5)
                self.map_view.calcSpellLimit(self.map_view.spellRange)
            else:
                self.map_view.spellAreaType = 'single'
                self.map_view.spellRange = int(int(re.findall(r'\d+', spell_data['range'])[0]) / 5)
                self.map_view.spellDistance = 0
                self.map_view.calcSpellLimit(self.map_view.spellRange)

        # Build the _bonus_choice object so updateTargets has somewhere to write targets
        matches = [x for x in self.turnChoices if x.name == action_name
                   and getattr(x, 'action_type', 'action') == 'bonus_action']
        self._bonus_choice = matches[0] if matches else None
        for spec in getattr(actor, 'bonuses', []):
            if spec['name'] == action_name and spec['kind'] in ('charge', 'teleport'):
                self.map_view.spellAreaType = 'single'
                self.map_view.spellRange = int(spec.get('range', actor.speed * spec.get('speed', 1)) / 5)
                self.map_view.spellDistance = 0
                self.map_view.calcSpellLimit(self.map_view.spellRange)

    def _setup_target_params(self):
        """Configure spell/weapon area parameters on the map view for the current action."""
        actor = self.map_view.curActor
        if actor is None:
            return

        newMoves = calcMoveHexes(actor, self.myEncounter.map)
        self.map_view.setCurMoveCoords(newMoves)

        action = self.turn_action_panel.action_dropdown.currentText()
        weapons = [x.name for x in actor.weaponList]

        # Reset area parameters
        self.map_view.spellAreaType = None
        self.map_view.spellRange = None
        self.map_view.spellDistance = None
        self.map_view.spell_centers = []
        self.map_view.spell_tree = None
        self.map_view.spell_index = []

        spell_data = None
        if action in getattr(actor, 'specialActions', {}):
            self.map_view.spellAreaType = 'special'
            self.map_view.special_spec = actor.specialActions[action]
            self.map_view.special_aim = None
            return
        if action in actor.spells:
            raw = actor.spells[action]
            # Monsters store spells as [count, dict]; players store dict directly
            spell_data = raw[1] if isinstance(raw, list) else raw
        
        if spell_data is not None:
            area = spell_data.get('area', '')
            if 'cone' in area:
                self.map_view.spellAreaType = 'cone'
                self.map_view.spellRange = None
                self.map_view.spellDistance = int(int(re.findall(r'\d+', area)[0]) / 5)
            elif 'sphere' in area:
                self.map_view.spellAreaType = 'sphere'
                self.map_view.spellRange = int(int(re.findall(r'\d+', spell_data['range'])[0]) / 5)
                self.map_view.spellDistance = int(int(re.findall(r'\d+', area)[0]) / 5)
                self.map_view.calcSpellLimit(self.map_view.spellRange)
            elif 'line' in area:
                self.map_view.spellAreaType = 'line'
                self.map_view.spellRange = None
                self.map_view.spellDistance = int(int(re.findall(r'\d+', area)[0]) / 5)
            elif 'square' in area:
                self.map_view.spellAreaType = 'square'
                self.map_view.spellRange = int(int(re.findall(r'\d+', spell_data['range'])[0]) / 5)
                self.map_view.spellDistance = int(int(re.findall(r'\d+', area)[0]) / 5)
                self.map_view.calcSpellLimit(self.map_view.spellRange)
            else:  # single target spell
                self.map_view.spellAreaType = 'single'
                self.map_view.spellRange = int(int(re.findall(r'\d+', spell_data['range'])[0]) / 5)
                self.map_view.spellDistance = 0
                self.map_view.calcSpellLimit(self.map_view.spellRange)
        elif action in weapons:
            weapon = actor.weaponList[weapons.index(action)]
            sequence = getattr(actor, "attackSequences", {}).get(action)
            if sequence:
                weapon = min((w for w in actor.weaponList if w.name in sequence), key=lambda w: w.range)
            self.map_view.spellAreaType = 'single'
            self.map_view.spellRange = weapon.range / 5
            self.map_view.spellDistance = 0
            self.map_view.calcSpellLimit(self.map_view.spellRange)
        elif action == 'dash':
            newMoves = calcMoveHexes(actor, self.myEncounter.map, type='dash')
            self.map_view.setCurMoveCoords(newMoves)
    
    def moveButton(self):
        hexIndex = self.map_view.getCurActorHexIndex()
        if self.turnChoice is not None and self.actor is not None and hexIndex is not None:
            currLocation = list(self.myEncounter.map.arrayCenters)[hexIndex]
            self.turnChoice.moveCoord = currLocation
            dist, new_move_hexes = self.controller.move_actor(self.actor, currLocation, hexIndex)
            self.map_view.setCurMoveCoords(new_move_hexes)

    def endTurnButton(self):
        self._set_target_mode(False)
        self.map_view.affected = None
        # Clear distance mode on new turn
        self.distance_button.setChecked(False)
        self.map_view.set_distance_mode(False)

        # Snapshot positions of all actors before end_turn runs automated monster turns
        all_actors_now = list(self.myEncounter.totalList)
        positions_before = {a.actor_id: self._actor_hex_idx(a) for a in all_actors_now}
        prev_actor = self.actor

        # Record end-of-turn state for the current actor before advancing
        self._record_turn_end(self.actor)

        self._prepare_turn_log()
        automated_serial = self._turn_serial  # serial active during monster auto-turns

        turns = self.controller.end_turn(self.actor)
        if turns is None:
            return

        # Record turn data for any automated actors that ran during end_turn
        for a in list(self.myEncounter.totalList):
            if a is prev_actor:
                continue  # already recorded above
            from_idx = positions_before.get(a.actor_id)
            to_idx = self._actor_hex_idx(a)
            if from_idx is not None:
                rec = self._turn_records.setdefault(a.actor_id, {})
                rec['from_idx'] = from_idx
                rec['to_idx'] = to_idx
                rec['serial'] = automated_serial

        if turns is not None:
            self.actor = turns[0]
            self.turnChoices = turns[2]
            self.turnChoice = turns[3]
            self.turn_action_panel.update_turn_panel(self.actor, self.turnChoices, self.turnChoice)

        self.turn_action_panel.buildSpellSlots(self.actor)
        self.updateTurnOrder()

        # Reset action economy for the new turn
        self._action_used = False
        self._bonus_action_used = False
        self._bonus_choice = None
        self.turn_action_panel.take_turn_button.setEnabled(True)
        self.turn_action_panel.action_dropdown.setEnabled(True)
        self.turn_action_panel.bonus_take_turn_button.setEnabled(True)
        self.turn_action_panel.bonus_action_dropdown.setEnabled(True)

        # Record start-of-turn state for the new actor
        self._record_turn_start(self.actor)
        self.saveTurnSnapshot()

    def takeTurnButton(self):
        if self._action_used:
            return
        hexIndex = self.map_view.getCurActorHexIndex()
        if self.turnChoice is not None and self.actor is not None:
            if hexIndex is not None:
                currLocation = list(self.myEncounter.map.arrayCenters)[hexIndex]
                self.turnChoice.moveCoord = currLocation
            currAction = self.turn_action_panel.action_dropdown.currentText()
            self.turnChoice.type = [x.type for x in self.turnChoices if x.name == currAction][0]
            self.turnChoice.name = currAction
            if self.turnChoice.type == 'special':
                from engine.special import targets_for
                spec = self.actor.specialActions[currAction]
                if not spec.get('field') and not targets_for(
                        self.actor, self.myEncounter.map, spec, self.turnChoice.castCoord):
                    self._map_status.showMessage("Select a valid target for this special attack.", 3000)
                    return

            # Keep the one-click shortcut for assigning every attack to one target.
            if (self.turnChoice.type == 'Wdmg'
                    and self._num_attacks > 1
                    and len(self.turnChoice.targets) < self._num_attacks
                    and len(self.turnChoice.targets) == 1):
                target_name = self.myEncounter.map.arrayCenters.get(
                    self.turnChoice.targets[0], None
                )
                target_name = getattr(target_name, 'name', 'the target') if target_name else 'the target'
                reply = QMessageBox.question(
                    self,
                    "Multi-Attack Target",
                    f"Only 1 target selected for {self._num_attacks} attacks.\n"
                    f"Attack {target_name} {self._target_name_plural(self._num_attacks)}?",
                    QMessageBox.Yes | QMessageBox.Cancel,
                    QMessageBox.Yes,
                )
                if reply != QMessageBox.Yes:
                    return
                # Fill remaining attack slots with the same target
                self.turnChoice.targets = self.turnChoice.targets * self._num_attacks

            self._set_target_mode(False)
            # Snapshot actor position before the action so we can measure distance moved
            pre_index = get_actor_anchor_index(self.actor, self.myEncounter.map)
            if self.controller.take_action(self.actor, self.turnChoice) is False:
                self.turn_action_panel.log('Action unavailable. Check targets and remaining uses.')
                return
            # Reduce speed by distance the actor moved during the action
            post_index = get_actor_anchor_index(self.actor, self.myEncounter.map)
            if pre_index is not None and post_index is not None and pre_index != post_index:
                dist = self.myEncounter.map.distanceCalc(post_index, pre_index)
                self.actor.speed = max(0, self.actor.speed - getattr(self.actor, 'lastMoveCost', dist) * 5)
            self.actor.hasAction = False
            self._action_used = True
            if not self.actor.hasBonusAction:
                self._bonus_action_used = True
                self.turn_action_panel.bonus_take_turn_button.setEnabled(False)
                self.turn_action_panel.bonus_action_dropdown.setEnabled(False)
            self.turn_action_panel.take_turn_button.setEnabled(False)
            self.turn_action_panel.action_dropdown.setEnabled(False)
            self.turn_action_panel.buildSpellSlots(self.actor)
            # Sync map positions (action may have moved the actor) and update move range
            self.map_view.loadFromEncounter(self.myEncounter)
            newMoveHexes = calcMoveHexes(self.actor, self.myEncounter.map)
            self.map_view.setCurMoveCoords(newMoveHexes)
            # One-spell rule: if action was a level 1+ spell, disable bonus action spells
            self._apply_one_spell_rule()

    @staticmethod
    def _target_name_plural(n: int) -> str:
        """Return 'twice', 'three times', etc."""
        return {1: 'once', 2: 'twice', 3: 'three times'}.get(n, f'{n} times')

    def bonusTurnButton(self):
        """Execute the selected bonus action."""
        if self._bonus_action_used:
            return
        hexIndex = self.map_view.getCurActorHexIndex()
        if self.turnChoices is None or self.actor is None:
            return
        currAction = self.turn_action_panel.bonus_action_dropdown.currentText()
        if not currAction or currAction == '—':
            return
        # Use _bonus_choice if already built by target selection, otherwise find it
        bonus_choice = self._bonus_choice
        if bonus_choice is None or bonus_choice.name != currAction:
            matches = [x for x in self.turnChoices if x.name == currAction
                       and getattr(x, 'action_type', 'action') == 'bonus_action']
            if not matches:
                return
            bonus_choice = matches[0]
        if hexIndex is not None:
            currLocation = list(self.myEncounter.map.arrayCenters)[hexIndex]
            bonus_choice.moveCoord = currLocation
        if self.controller.take_action(self.actor, bonus_choice) is False:
            self.turn_action_panel.log('Bonus action unavailable. Check targets and remaining uses.')
            return
        self.actor.hasBonusAction = False
        if not self.actor.hasAction:
            self._action_used = True
            self.turn_action_panel.take_turn_button.setEnabled(False)
            self.turn_action_panel.action_dropdown.setEnabled(False)
        self._bonus_action_used = True
        self._bonus_choice = None
        self.turn_action_panel.bonus_take_turn_button.setEnabled(False)
        self.turn_action_panel.bonus_action_dropdown.setEnabled(False)
        self.turn_action_panel.buildSpellSlots(self.actor)
        # Sync map positions and update move range
        self.map_view.loadFromEncounter(self.myEncounter)
        newMoveHexes = calcMoveHexes(self.actor, self.myEncounter.map)
        self.map_view.setCurMoveCoords(newMoveHexes)
        # One-spell rule: if bonus action was a spell, restrict action dropdown to cantrips/non-spells
        self._apply_one_spell_rule()

    def _apply_one_spell_rule(self):
        """Enforce D&D 5e one-spell-per-turn rule between actions and bonus actions."""
        if self.turnChoices is None:
            return
        # Determine if a bonus action SPELL was used
        bonus_spell_used = self._bonus_action_used and any(
            x.name == self.turn_action_panel.bonus_action_dropdown.currentText()
            and x.type in ('Sdmg', 'cc', 'heal')
            for x in self.turnChoices
            if getattr(x, 'action_type', 'action') == 'bonus_action'
        )
        # Determine if an action-slot LEVEL 1+ spell was used
        action_spell_used = self._action_used and any(
            x.name == self.turn_action_panel.action_dropdown.currentText()
            and x.type in ('Sdmg', 'cc', 'heal')
            and self.actor.spells.get(x.name, {}).get('lvl', 0) >= 1
                if isinstance(self.actor.spells.get(x.name), dict) else False
            for x in self.turnChoices
            if getattr(x, 'action_type', 'action') == 'action'
        )
        # If bonus spell used → disable non-cantrip action spells if action not yet used
        if bonus_spell_used and not self._action_used:
            for x in self.turnChoices:
                if (getattr(x, 'action_type', 'action') == 'action'
                        and x.type in ('Sdmg', 'cc', 'heal')):
                    spell_data = self.actor.spells.get(x.name)
                    lvl = spell_data.get('lvl', 0) if isinstance(spell_data, dict) else 0
                    if lvl >= 1:
                        # Grey out non-cantrip spells in action dropdown
                        idx = self.turn_action_panel.action_dropdown.findText(x.name)
                        if idx >= 0:
                            self.turn_action_panel.action_dropdown.model.item(idx).setEnabled(False)
        # If action-level spell used → disable bonus action spell dropdown if not yet used
        if action_spell_used and not self._bonus_action_used:
            self.turn_action_panel.bonus_take_turn_button.setEnabled(False)
            self.turn_action_panel.bonus_action_dropdown.setEnabled(False)

    def bonusActionChanged(self, text):
        """Update target params when the bonus action dropdown changes."""
        if not text or text == '—':
            return
        # Reuse _setup_target_params logic: feed the bonus action dropdown selection
        # temporarily into the action dropdown so it can be handled, then restore.
        prev = self.turn_action_panel.action_dropdown.currentText()
        idx = self.turn_action_panel.action_dropdown.findText(text)
        if idx < 0:
            # Item only in bonus dropdown — add temporarily for target setup
            self.map_view.spellAreaType = None
            self.map_view.spellRange = None
            self.map_view.spellDistance = None

    def run_command(self):
        if not self.start_button.isEnabled():
            return
        self.turn_action_panel.log('Starting Combat!')
        self._map_status.showMessage("Combat started")
        # Lock out pre-encounter repositioning and clear any multi-selection
        self._set_preparation(False)
        self.map_view._clear_multi_selection()
        self._prepare_turn_log()
        turns = self.myEncounter.calcTurn()
        if turns is None:
            self.turn_action_panel.set_encounter_active(False)
            if not self.myEncounter.map.party or not self.myEncounter.map.enemy:
                self._on_encounter_ended("Party" if self.myEncounter.map.party else "Enemy")
            else:
                self._map_status.showMessage("Automated turn limit reached. Check the map and manual controls.")
            return
        self.actor = turns[0]
        self.map_view.setCurTurn(self.actor)
        self.turnChoices = turns[2]
        self.turnChoice = turns[3]
        self.turn_action_panel.update_turn_panel(self.actor, self.turnChoices, self.turnChoice)
        self.turn_action_panel.buildSpellSlots(self.actor)
        self.updateTurnOrder()
        # Enable turn controls and lock out the start button
        self.turn_action_panel.set_encounter_active(True)
        self.start_button.setEnabled(False)
        # Record starting position for first actor
        self._record_turn_start(self.actor)
        self.saveTurnSnapshot()

    def testingTheory(self):
        self.myEncounter.preCombat(self.map_view)
        self.myEncounter.map.combatLog = self.turn_action_panel.log
        # Red outline is now managed by setCurTurn — trigger it for the starting actor
        curActor = self._get_current_actor()
        self.map_view.setCurTurn(curActor)
        self.updateTurnOrder()

        # Populate party health widget now that preCombat has set up actors
        self.party_health_widget.populate(list(self.myEncounter.totalList))

        # Enable pre-encounter drag mode so actors can be repositioned before combat
        self.map_view._map_obj_ref = self.myEncounter.map
        self._set_preparation(True)

        # Sync any walls that were painted before the map was created
        if self.map_view._wall_indices:
            self._on_walls_changed(set(self.map_view._wall_indices))

    
        





#myMap = Map('mazeEngine',dmSimPath + "\\App\\Maps\\maze Engine.webp", 10, myPlayers)

#app = QApplication([])

#window = MapWidget(myEncounter)
#window.show()

#app.exec()


