import json
from pathlib import Path

from PyQt5.QtWidgets import (
    QWidget, QLabel, QLineEdit, QSpinBox, QPushButton,
    QFileDialog, QVBoxLayout, QHBoxLayout, QGroupBox, QListWidget,
    QCheckBox, QMessageBox, QDoubleSpinBox, QTextEdit, QGridLayout, QComboBox, QScrollArea, QDialog
)
from PyQt5.QtGui import QPixmap, QFont
from PyQt5.QtCore import Qt, QObject, pyqtSignal
import pathlib
import sys

_root = pathlib.Path(__file__).parent.parent
if getattr(sys, 'frozen', False):
    import app_paths as _ap
    _root = _ap.APP_ROOT
    _data_root = _ap.DATA_ROOT
else:
    _data_root = _root
sys.path.insert(1, str(_root))
sys.path.insert(2, str(_root / 'actors' / 'statReader'))

from app_paths import atomic_write
from model.monster import catalog_records, catalog_errors
from textReader import buildMonsterFromString


class MonsterStore(QObject):
    catalogChanged = pyqtSignal()

    def __init__(self, file_path=None):
        super().__init__()
        if file_path is None:
            # file is at workspace_root/actors/savedObjs/monsters.json
            file_path = _data_root / "actors" / "savedObjs" / "monsters.json"

        self.file_path = Path(file_path)
        self.monsters = {}
        self.load()

    def load(self):
        if self.file_path.exists():
            with open(self.file_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            self.monsters = catalog_records(data)
        else:
            self.monsters = {}
        self.errors = catalog_errors(self.monsters)
        self.catalogChanged.emit()

    def save(self):
        self._commit(self.monsters)

    def _commit(self, records):
        errors = catalog_errors(records)
        atomic_write(self.file_path, json.dumps(records, indent=2).encode("utf-8"))
        self.monsters, self.errors = records, errors
        self.catalogChanged.emit()

    def validation_error(self, name):
        if name not in self.monsters:
            return "Unknown monster"
        return self.errors.get(name, "")

    def get_playable_names(self):
        return sorted(self.monsters.keys() - self.errors.keys())

    def get_names(self):
        return sorted(self.monsters.keys())

    def is_user_generated(self, name):
        record = self.get(name)
        return isinstance(record, dict) and record.get("userGenerated") is True

    def delete_user_generated(self, names):
        remove = {name for name in names if self.is_user_generated(name)}
        if remove:
            self._commit({k: v for k, v in self.monsters.items() if k not in remove})

    def get(self, name):
        return self.monsters.get(name)

    def upsert(self, name, data):
        previous = self.get(name)
        if isinstance(previous, dict):
            data = {**previous, **data}
        self._commit({**self.monsters, name: data})

    def delete(self, name):
        if name in self.monsters:
            self._commit({key: record for key, record in self.monsters.items() if key != name})

    def dump_monster(self, monster_obj):
        """Convert a Monster object to dict and save it, similar to MonsterDump."""
        # Convert weaponList to dicts
        newList = []
        for weap in monster_obj.weaponList:
            newList.append(weap.__dict__)
        
        # Convert legActionWeapon to dicts
        legList = []
        for weap in monster_obj.legActionWeapon:
            legList.append(weap.__dict__)

        # Temporarily modify the object for serialization
        original_weaponList = monster_obj.weaponList
        original_legActionWeapon = monster_obj.legActionWeapon
        monster_obj.weaponList = newList
        monster_obj.legActionWeapon = legList
        
        # Serialize to dict
        jsonObj = json.dumps(monster_obj.__dict__)
        test = json.loads(jsonObj)
        
        # Remove unwanted keys
        keys_to_delete = ["maxLegActions", "initTF", "initSpells", "cc", "initMod", "spellDC", "maxLegRes", "reaction", "optRange"]
        for key in keys_to_delete:
            test.pop(key, None)
        
        # Restructure legActions
        test["legActions"] = [test["legActions"], test["legActionWeapon"]]
        del test["legActionWeapon"]
        
        # Get name and remove from dict
        name = test.pop('name')
        
        # Restore original object
        monster_obj.weaponList = original_weaponList
        monster_obj.legActionWeapon = original_legActionWeapon
        
        # Upsert to store
        self.upsert(name, test)


def set_font(widget, size, weight=QFont.Normal, monospace=False):
    if monospace:
        font = QFont("Consolas")
    else:
        font = widget.font()

    font.setPointSize(size)
    font.setWeight(weight)
    widget.setFont(font)


class MonsterEditor(QWidget):
    """Simple editor for monsters stored in actors/savedObjs/monsters.json

    Data is stored as a dict keyed by monster name. Each monster is a dict
    containing at least: name, cr, ac, hp, image
    """

    def __init__(self, store: MonsterStore = None):
        super().__init__()
        self.store = store or MonsterStore()
        self.all_names = []
        self.current_monster = None

        self.setWindowTitle("Monster Editor")

        self.scroll_area = QScrollArea(self)
        self.container = QWidget()
        main = QVBoxLayout(self.container)

        # DB list
        db_box = QGroupBox("Monster Database")
        db_layout = QVBoxLayout()

        # Search bar
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search monsters...")
        self.search_input.textChanged.connect(self.filter_monsters)
        db_layout.addWidget(self.search_input)
        self.repair_only = QCheckBox()
        self.repair_only.toggled.connect(self.filter_monsters)
        db_layout.addWidget(self.repair_only)
        self.user_only = QCheckBox("Show only user-generated monsters")
        self.user_only.toggled.connect(self.filter_monsters)
        db_layout.addWidget(self.user_only)
        self.validation_label = QLabel()
        self.validation_label.setWordWrap(True)
        self.validation_label.hide()
        db_layout.addWidget(self.validation_label)

        # List and buttons
        list_layout = QHBoxLayout()

        self.list_widget = QListWidget()
        self.list_widget.currentTextChanged.connect(self.load_monster)

        btn_col = QVBoxLayout()
        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(self.delete_selected)
        read_btn = QPushButton("Read Monster from Text")
        read_btn.clicked.connect(self.read_monster_from_text)

        btn_col.addWidget(refresh_btn)
        btn_col.addWidget(del_btn)
        self.delete_shown = QPushButton("Delete shown user-generated monsters")
        self.delete_shown.clicked.connect(self.delete_shown_user_generated)
        btn_col.addWidget(self.delete_shown)
        # Installed campaigns keep their own catalog across application updates.
        if getattr(sys, "frozen", False):
            add_bundled = QPushButton("Add missing user-generated monsters")
            add_bundled.clicked.connect(self.add_bundled_monsters)
            btn_col.addWidget(add_bundled)
        btn_col.addWidget(read_btn)
        btn_col.addStretch()

        list_layout.addWidget(self.list_widget)
        list_layout.addLayout(btn_col)
        db_layout.addLayout(list_layout)
        db_box.setLayout(db_layout)

        main.addWidget(db_box)
        self.source_block = QTextEdit()
        self.source_block.setReadOnly(True)
        self.source_block.setToolTip("Original stat block for reference. Some abilities require manual play.")
        self.source_block.hide()
        main.addWidget(self.source_block)

        # Core info
        info_box = QGroupBox("Monster Info")
        info_layout = QHBoxLayout()

        left_col = QVBoxLayout()
        right_col = QVBoxLayout()

        self.name_input = QLineEdit()
        self.cr_input = QLineEdit()
        self.ac_input = QSpinBox()
        self.ac_input.setRange(0, 100)
        self.hp_input = QSpinBox()
        self.hp_input.setRange(0, 9999)

        left_col.addWidget(QLabel("Name"))
        left_col.addWidget(self.name_input)
        left_col.addWidget(QLabel("CR"))
        left_col.addWidget(self.cr_input)

        right_col.addWidget(QLabel("AC"))
        right_col.addWidget(self.ac_input)
        right_col.addWidget(QLabel("HP"))
        right_col.addWidget(self.hp_input)

        info_layout.addLayout(left_col)
        info_layout.addLayout(right_col)
        info_box.setLayout(info_layout)

        main.addWidget(info_box)

        # Weapons
        weapons_box = QGroupBox("Weapons")
        weapons_layout = QVBoxLayout()
        self.weapon_container = QVBoxLayout()
        weapons_layout.addLayout(self.weapon_container)
        add_weapon_btn = QPushButton("+ Add Weapon")
        add_weapon_btn.clicked.connect(self.add_weapon)
        weapons_layout.addWidget(add_weapon_btn)
        weapons_box.setLayout(weapons_layout)
        main.addWidget(weapons_box)

        self.weapon_widgets = []

        # Speed and Size
        speed_size_box = QGroupBox("Speed and Size")
        speed_size_layout = QHBoxLayout()
        self.speed_input = QSpinBox()
        self.speed_input.setRange(0, 200)
        self.size_input = QSpinBox()
        self.size_input.setRange(1, 1000)
        speed_size_layout.addWidget(QLabel("Speed"))
        speed_size_layout.addWidget(self.speed_input)
        speed_size_layout.addWidget(QLabel("Size"))
        speed_size_layout.addWidget(self.size_input)
        speed_size_box.setLayout(speed_size_layout)
        main.addWidget(speed_size_box)

        # Ability Modifiers
        mods_box = QGroupBox("Ability Modifiers")
        mods_layout = QGridLayout()
        self.mods = {}
        abilities = ["Strength", "Dexterity", "Constitution", "Intelligence", "Wisdom", "Charisma"]
        for i, abil in enumerate(abilities):
            lbl = QLabel(abil)
            spin = QSpinBox()
            spin.setRange(-10, 30)
            self.mods[abil] = spin
            mods_layout.addWidget(lbl, 0, i)
            mods_layout.addWidget(spin, 1, i)
        mods_box.setLayout(mods_layout)
        main.addWidget(mods_box)

        # Turn Factors
        tf_box = QGroupBox("Turn Factors")
        tf_layout = QGridLayout()
        self.tf_inputs = {}
        tf_keys = ["Melee", "Ranged", "Ranged Spell", "Spell CC"]
        for i, key in enumerate(tf_keys):
            lbl = QLabel(key)
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 10.0)
            spin.setSingleStep(0.1)
            self.tf_inputs[key] = spin
            tf_layout.addWidget(lbl, 0, i)
            tf_layout.addWidget(spin, 1, i)
        tf_box.setLayout(tf_layout)
        main.addWidget(tf_box)

        # Spell Attack Mod
        spell_mod_box = QGroupBox("Spell Attack Mod")
        spell_mod_layout = QHBoxLayout()
        self.spell_mod_input = QSpinBox()
        self.spell_mod_input.setRange(-10, 20)
        spell_mod_layout.addWidget(QLabel("Spell Attack Mod"))
        spell_mod_layout.addWidget(self.spell_mod_input)
        spell_mod_box.setLayout(spell_mod_layout)
        main.addWidget(spell_mod_box)

        # Legendary Resistance and Actions
        leg_box = QGroupBox("Legendary")
        leg_layout = QVBoxLayout()

        # Top row: Leg Res, Leg Actions, Leg Action Weapon label
        top_layout = QHBoxLayout()
        self.leg_res_input = QSpinBox()
        self.leg_res_input.setRange(0, 10)
        self.leg_actions_input = QSpinBox()
        self.leg_actions_input.setRange(0, 10)
        top_layout.addWidget(QLabel("Leg Res"))
        top_layout.addWidget(self.leg_res_input)
        top_layout.addWidget(QLabel("Leg Actions"))
        top_layout.addWidget(self.leg_actions_input)
        top_layout.addStretch()
        leg_layout.addLayout(top_layout)

        # Leg Action Weapons container
        self.leg_weapon_container = QVBoxLayout()
        leg_layout.addLayout(self.leg_weapon_container)

        # Add button
        add_leg_weapon_btn = QPushButton("+ Add Legendary Weapon")
        add_leg_weapon_btn.clicked.connect(self.add_leg_action_weapon)
        leg_layout.addWidget(add_leg_weapon_btn)

        leg_box.setLayout(leg_layout)
        main.addWidget(leg_box)

        self.leg_action_weapon_inputs = []

        self.update_leg_weapon_combo()

        # Load spell names
        spell_file = _data_root / "spells" / "spellList.json"
        with open(spell_file, "r", encoding="utf-8") as f:
            self.spell_names = sorted(json.load(f).keys())

        spells_box = QGroupBox("Spells")
        spells_layout = QVBoxLayout()
        self.spell_container = QVBoxLayout()
        spells_layout.addLayout(self.spell_container)
        add_spell_btn = QPushButton("+ Add Spell")
        add_spell_btn.clicked.connect(self.add_spell)
        spells_layout.addWidget(add_spell_btn)
        spells_box.setLayout(spells_layout)
        main.addWidget(spells_box)

        self.spell_entries = []

        multi_box = QGroupBox("MultiAttack")
        multi_layout = QVBoxLayout()
        self.multi_container = QVBoxLayout()
        multi_layout.addLayout(self.multi_container)
        add_multi_btn = QPushButton("+ Add Multiattack")
        add_multi_btn.clicked.connect(self.add_multiattack)
        multi_layout.addWidget(add_multi_btn)
        multi_box.setLayout(multi_layout)
        main.addWidget(multi_box)

        self.multi_entries = []

        # image picker
        image_box = QGroupBox("Monster Image")
        image_layout = QHBoxLayout()
        self.image_label = QLabel("No Image")
        self.image_label.setFixedSize(100, 100)
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setStyleSheet("border: 1px solid #666;")
        img_btn = QPushButton("Choose Image")
        img_btn.clicked.connect(self.pick_image)
        image_layout.addWidget(self.image_label)
        image_layout.addWidget(img_btn)
        image_box.setLayout(image_layout)
        main.addWidget(image_box)

        # save button
        save_btn = QPushButton("Save Monster")
        save_btn.clicked.connect(self.save_monster)
        main.addWidget(save_btn)

        self.refresh()

        self.scroll_area.setWidget(self.container)
        self.scroll_area.setWidgetResizable(True)

        self.setLayout(QVBoxLayout())
        self.layout().addWidget(self.scroll_area)

    def update_leg_weapon_combo(self):
        for item in self.leg_action_weapon_inputs:
            combo = item["combo"]
            previous = combo.currentText()
            combo.clear()
            combo.addItem("None")
            for w in self.weapon_widgets:
                name = w["name"].text().strip()
                if name:
                    combo.addItem(name)
            combo.setCurrentText(previous)

    def add_weapon(self):
        row = QHBoxLayout()

        name = QLineEdit()
        name.setPlaceholderText("Name")

        atk_type = QComboBox()
        atk_type.addItems(["Melee", "Ranged"])

        rng = QSpinBox()
        rng.setRange(0, 500)

        atk_mod = QSpinBox()
        atk_mod.setRange(-10, 20)

        dice_count = QSpinBox()
        dice_count.setRange(1, 10)

        dice_type = QComboBox()
        dice_type.addItems(["d4", "d6", "d8", "d10", "d12"])

        dmg_mod = QSpinBox()
        dmg_mod.setRange(-10, 20)
        from engine.rules import DAMAGE_TYPES
        damage_type = QComboBox()
        damage_type.addItems(["Untyped", *DAMAGE_TYPES])
        damage_type.setToolTip("Damage type for the first group of dice")

        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(lambda: self.delete_weapon(row))

        for w in [name, atk_type, rng, atk_mod, dice_count, dice_type, dmg_mod, damage_type, del_btn]:
            row.addWidget(w)

        self.weapon_container.addLayout(row)

        self.weapon_widgets.append({
            "name": name,
            "type": atk_type,
            "range": rng,
            "attack_mod": atk_mod,
            "dice_count": dice_count,
            "dice_type": dice_type,
            "damage_mod": dmg_mod,
            "damage_type": damage_type,
            "delete_btn": del_btn,
            "layout": row
        })

        # Apply current font size to new widgets
        mw = self.window()
        if mw is not None:
            try:
                base = mw.TextScale.size(mw.text_scale)
                for widget in [name, atk_type, rng, atk_mod, dice_count, dice_type, dmg_mod, del_btn]:
                    try:
                        set_font(widget, base)
                    except Exception:
                        pass
            except Exception:
                pass

        name.textChanged.connect(self.update_leg_weapon_combo)
        name.textChanged.connect(self.update_multi_combos)
        self.update_leg_weapon_combo()
        self.update_multi_combos()

    def delete_weapon(self, layout):
        # Find the index of the layout in weapon_container
        for i in range(self.weapon_container.count()):
            item = self.weapon_container.itemAt(i)
            if item.layout() == layout:
                # Remove from container
                self.weapon_container.takeAt(i)
                # Delete the layout and its widgets
                self._clear_layout(layout)
                # Remove from weapon_widgets
                for j, w in enumerate(self.weapon_widgets):
                    if w["layout"] == layout:
                        del self.weapon_widgets[j]
                        break
                break

        self.update_leg_weapon_combo()
        self.update_multi_combos()

    def add_leg_action_weapon(self):
        row = QHBoxLayout()

        combo = QComboBox()
        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(lambda: self.delete_leg_action_weapon(row))

        row.addWidget(QLabel("Leg Action Weapon"))
        row.addWidget(combo)
        row.addWidget(del_btn)

        self.leg_weapon_container.addLayout(row)

        self.leg_action_weapon_inputs.append({
            "combo": combo,
            "layout": row,
            "delete_btn": del_btn
        })

        # Apply current font size to new widgets
        mw = self.window()
        if mw is not None:
            try:
                base = mw.TextScale.size(mw.text_scale)
                for widget in [combo, del_btn]:
                    try:
                        set_font(widget, base)
                    except Exception:
                        pass
                # Also apply to the QLabel in the row
                for i in range(row.count()):
                    item = row.itemAt(i)
                    if item.widget() and isinstance(item.widget(), QLabel):
                        try:
                            set_font(item.widget(), base)
                        except Exception:
                            pass
            except Exception:
                pass

        self.update_leg_weapon_combo()

    def delete_leg_action_weapon(self, layout):
        # Find and remove
        for i, item in enumerate(self.leg_action_weapon_inputs):
            if item["layout"] == layout:
                # Remove from container
                for j in range(self.leg_weapon_container.count()):
                    if self.leg_weapon_container.itemAt(j).layout() == layout:
                        self.leg_weapon_container.takeAt(j)
                        break
                # Delete widgets
                self._clear_layout(layout)
                del self.leg_action_weapon_inputs[i]
                break

    def clear_leg_action_weapons(self):
        while self.leg_weapon_container.count():
            item = self.leg_weapon_container.takeAt(0)
            if item.layout():
                self._clear_layout(item.layout())
        self.leg_action_weapon_inputs.clear()

    def add_spell(self):
        row = QHBoxLayout()

        combo = QComboBox()
        combo.setEditable(True)
        combo.addItems(self.spell_names)

        count_spin = QSpinBox()
        count_spin.setRange(0, 100)

        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(lambda: self.delete_spell(row))

        row.addWidget(combo)
        row.addWidget(count_spin)
        row.addWidget(del_btn)

        self.spell_container.addLayout(row)

        self.spell_entries.append({
            "combo": combo,
            "count": count_spin,
            "layout": row,
            "delete_btn": del_btn
        })

        # Apply current font size to new widgets
        mw = self.window()
        if mw is not None:
            try:
                base = mw.TextScale.size(mw.text_scale)
                for widget in [combo, count_spin, del_btn]:
                    try:
                        set_font(widget, base)
                    except Exception:
                        pass
            except Exception:
                pass

    def delete_spell(self, layout):
        for i, entry in enumerate(self.spell_entries):
            if entry["layout"] == layout:
                for j in range(self.spell_container.count()):
                    if self.spell_container.itemAt(j).layout() == layout:
                        self.spell_container.takeAt(j)
                        break
                self._clear_layout(layout)
                del self.spell_entries[i]
                break

    def clear_spells(self):
        while self.spell_container.count():
            item = self.spell_container.takeAt(0)
            if item.layout():
                self._clear_layout(item.layout())
        self.spell_entries.clear()

    def update_multi_combos(self):
        weapon_names = [w["name"].text().strip() for w in self.weapon_widgets if w["name"].text().strip()]
        for entry in self.multi_entries:
            combo = entry["combo"]
            current = combo.currentText()
            combo.clear()
            combo.addItems(weapon_names)
            if current in weapon_names:
                combo.setCurrentText(current)

    def add_multiattack(self):
        row = QHBoxLayout()

        combo = QComboBox()
        weapon_names = [w["name"].text().strip() for w in self.weapon_widgets if w["name"].text().strip()]
        combo.addItems(weapon_names)

        count_spin = QSpinBox()
        count_spin.setRange(1, 10)

        del_btn = QPushButton("Delete")
        del_btn.clicked.connect(lambda: self.delete_multiattack(row))

        row.addWidget(combo)
        row.addWidget(count_spin)
        row.addWidget(del_btn)

        self.multi_container.addLayout(row)

        self.multi_entries.append({
            "combo": combo,
            "count": count_spin,
            "layout": row,
            "delete_btn": del_btn
        })

        # Apply current font size to new widgets
        mw = self.window()
        if mw is not None:
            try:
                base = mw.TextScale.size(mw.text_scale)
                for widget in [combo, count_spin, del_btn]:
                    try:
                        set_font(widget, base)
                    except Exception:
                        pass
            except Exception:
                pass

    def delete_multiattack(self, layout):
        for i, entry in enumerate(self.multi_entries):
            if entry["layout"] == layout:
                for j in range(self.multi_container.count()):
                    if self.multi_container.itemAt(j).layout() == layout:
                        self.multi_container.takeAt(j)
                        break
                self._clear_layout(layout)
                del self.multi_entries[i]
                break

    def clear_multiattacks(self):
        while self.multi_container.count():
            item = self.multi_container.takeAt(0)
            if item.layout():
                self._clear_layout(item.layout())
        self.multi_entries.clear()
        while self.leg_weapon_container.count():
            item = self.leg_weapon_container.takeAt(0)
            if item.layout():
                self._clear_layout(item.layout())
        self.leg_action_weapon_inputs.clear()

    def clear_weapons(self):
        while self.weapon_container.count():
            item = self.weapon_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())
        self.weapon_widgets.clear()
        self.update_leg_weapon_combo()
        self.update_multi_combos()

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def applyFonts(self):
        mw = self.window()
        if mw is None:
            return

        try:
            base = mw.TextScale.size(mw.text_scale)
        except Exception:
            base = 11

        for w in (self.list_widget, self.name_input, self.cr_input, self.ac_input, self.hp_input,
                  self.speed_input, self.size_input, self.spell_mod_input, self.leg_res_input,
                  self.leg_actions_input):
            try:
                set_font(w, base)
            except Exception:
                pass

        for spin in self.mods.values():
            try:
                set_font(spin, base)
            except Exception:
                pass

        for spin in self.tf_inputs.values():
            try:
                set_font(spin, base)
            except Exception:
                pass

        # weapon widgets
        for weap in self.weapon_widgets:
            for widget in weap.values():
                if isinstance(widget, QWidget):
                    try:
                        set_font(widget, base)
                    except Exception:
                        pass

        # leg action weapon combos
        for item in self.leg_action_weapon_inputs:
            try:
                set_font(item["combo"], base)
            except Exception:
                pass
            try:
                set_font(item["delete_btn"], base)
            except Exception:
                pass

        # spell entries
        for entry in self.spell_entries:
            try:
                set_font(entry["combo"], base)
            except Exception:
                pass
            try:
                set_font(entry["count"], base)
            except Exception:
                pass
            try:
                set_font(entry["delete_btn"], base)
            except Exception:
                pass

        # multi entries
        for entry in self.multi_entries:
            try:
                set_font(entry["combo"], base)
            except Exception:
                pass
            try:
                set_font(entry["count"], base)
            except Exception:
                pass
            try:
                set_font(entry["delete_btn"], base)
            except Exception:
                pass

    def refresh(self):
        self.store.load()
        self.all_names = self.store.get_names()
        self.filter_monsters()

    def refresh_spells(self):
        """Preserve unsaved spell picks while updating available choices."""
        from model.monster import load_spellbook
        self.spell_names = sorted(load_spellbook())
        for row in self.spell_entries:
            combo = row["combo"]
            current = combo.currentText()
            combo.clear()
            combo.addItems(self.spell_names)
            if current and current not in self.spell_names:
                combo.addItem(current)
            combo.setCurrentText(current)
        self.refresh()

    def filter_monsters(self):
        search_text = self.search_input.text().lower()
        filtered_names = [name for name in self.all_names if search_text in name.lower()]
        self.repair_only.setText(f"Show only monsters needing repair ({len(self.store.errors)})")
        if self.repair_only.isChecked():
            filtered_names = [name for name in filtered_names if name in self.store.errors]
        if self.user_only.isChecked():
            filtered_names = [name for name in filtered_names if self.store.is_user_generated(name)]
        self.delete_shown.setVisible(self.user_only.isChecked())
        self.delete_shown.setEnabled(bool(filtered_names))
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        self.list_widget.addItems(filtered_names)
        for i, name in enumerate(filtered_names):
            if name in self.store.errors:
                self.list_widget.item(i).setToolTip(self.store.errors[name])
        self.list_widget.blockSignals(False)

    def load_json_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open Monster JSON", "", "JSON Files (*.json)")
        if not path:
            return

        try:
            with open(path, encoding="utf-8-sig") as f:
                data = json.load(f)
            source = data.get("monsters", data) if isinstance(data, dict) else data
            records = catalog_records(data)
            if not records or any(not isinstance(k, str) or not k.strip()
                                  or not isinstance(v, dict) for k, v in records.items()):
                raise ValueError("Choose a nonempty catalog of named monster records.")
            if len(records) != len(source):
                raise ValueError("The selected catalog contains duplicate names.")
            errors = catalog_errors(records)
            omitted = len(self.store.monsters.keys() - records.keys())
            response = QMessageBox.question(
                self, "Replace monster catalog?",
                f"Replace all {len(self.store.monsters)} current records with {len(records)} "
                f"imported records? {omitted} existing names will disappear. "
                f"{len(errors)} imported records need repair before play. "
                "Saved encounters may refer to removed monsters.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
            )
            if response != QMessageBox.Yes:
                return
            self.store._commit(records)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            QMessageBox.warning(self, "Cannot import catalog", str(exc))
            return
        self.current_monster = None
        self.all_names = self.store.get_names()
        self.filter_monsters()

    def _confirm_replace(self, name):
        if name not in self.store.monsters:
            return True
        return QMessageBox.question(
            self, "Replace monster?", f"Save changes over {name} in the monster catalog?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        ) == QMessageBox.Yes

    def pick_image(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select Image", "", "Images (*.png *.jpg *.webp)")
        if path:
            px = QPixmap(path).scaled(100, 100, Qt.KeepAspectRatio)
            self.image_label.setPixmap(px)
            self.image_path = path

    def load_monster(self, name):
        if not name:
            return
        m = self.store.get(name)
        if not isinstance(m, dict):
            m = {}
        error = self.store.validation_error(name)
        self.validation_label.setText(f"Unavailable in encounters. {error}")
        self.validation_label.setVisible(bool(error))
        img = m.get("image", m.get("Image"))
        self.current_monster = name
        self.source_block.setPlainText(m.get("statBlock", ""))
        self.source_block.setVisible(bool(m.get("statBlock")))
        self.name_input.setText(m.get("name", name))
        self.cr_input.setText(str(m.get("cr", "")))
        self.ac_input.setValue(int(m.get("ac", 0)))
        hp_value = m.get('hp', m.get('health', 0))
        self.hp_input.setValue(int(hp_value))
        self.speed_input.setValue(int(m.get("speed", 30)))
        self.size_input.setValue(int(m.get("size", 25)))

        # mods
        for key, spin in self.mods.items():
            spin.setValue(int(m.get("modDict", {}).get(key, 10)))

        # turn factors
        for key, spin in self.tf_inputs.items():
            spin.setValue(float(m.get("turnFactors", {}).get(key, 1.0)))

        self.spell_mod_input.setValue(int(m.get("spellAttackMod", 0)))
        self.leg_res_input.setValue(int(m.get("legRes", 0)))
        self.leg_actions_input.setValue(int(m.get("legActions", [0, []])[0]))
        # self.leg_action_weapon_input.setText(str(m.get("legActions", [0, []])[1]))  # old line, removed

        # spells
        self.clear_spells()
        spells = m.get("spells", {})
        if isinstance(spells, dict):
            for spell, data in spells.items():
                if isinstance(data, list) and len(data) > 0:
                    count = int(data[0])
                elif isinstance(data, int):
                    count = data
                else:
                    count = 1
                self.add_spell()
                entry = self.spell_entries[-1]
                if entry["combo"].findText(spell) < 0:
                    entry["combo"].addItem(spell)
                entry["combo"].setCurrentText(spell)
                entry["count"].setValue(count)

        # weapons
        self.clear_weapons()
        weapons = m.get("weaponList", [])
        for weap in weapons:
            self.add_weapon()
            w = self.weapon_widgets[-1]
            w["original"] = weap
            types = weap.get("damageTypes") or []
            if types:
                w["damage_type"].setCurrentText(types[0])
            w["name"].setText(weap.get("name", ""))
            w["type"].setCurrentText(weap.get("attackType", "Melee"))
            w["range"].setValue(int(weap.get("range", 5)))
            w["attack_mod"].setValue(int(weap.get("attackMod", 0)))
            count = weap.get("diceCount") or [1]
            w["dice_count"].setValue(int(count[0] if isinstance(count, list) else count))
            dice_val = weap.get("diceType") or [4]
            if isinstance(count, list) and isinstance(dice_val, list) and len(count) > 1:
                w["extra_dice"] = list(zip(count[1:], dice_val[1:]))
                extra = " + ".join(f"{n}d{s} {types[i] if i < len(types) else ''}"
                                   for i, (n, s) in enumerate(w["extra_dice"], 1))
                w["layout"].addWidget(QLabel(f"+ {extra}"))
            if isinstance(dice_val, list):
                dice_val = dice_val[0]
            if isinstance(dice_val, int):
                dice_str = f"d{dice_val}"
            else:
                dice_str = str(dice_val)
            if w["dice_type"].findText(dice_str) < 0:
                w["dice_type"].addItem(dice_str)
            w["dice_type"].setCurrentText(dice_str)
            w["damage_mod"].setValue(int(weap.get("dmgMod", 0)))

        # multi
        self.clear_multiattacks()
        multi = m.get("multiAttack", {})
        if isinstance(multi, dict):
            for weapon, count in multi.items():
                self.add_multiattack()
                entry = self.multi_entries[-1]
                entry["combo"].setCurrentText(weapon)
                entry["count"].setValue(int(count))

        # leg action weapons
        self.clear_leg_action_weapons()
        leg_weapons = m.get("legActions", [0, []])[1]
        if isinstance(leg_weapons, list):
            for weapon_name in leg_weapons:
                self.add_leg_action_weapon()
                combo = self.leg_action_weapon_inputs[-1]["combo"]
                label = weapon_name["name"] if isinstance(weapon_name, dict) else weapon_name or "None"
                if combo.findText(label) < 0:
                    combo.addItem(label)
                combo.setCurrentText(label)
        elif isinstance(leg_weapons, str) and leg_weapons:
            self.add_leg_action_weapon()
            combo = self.leg_action_weapon_inputs[-1]["combo"]
            combo.setCurrentText(leg_weapons)
        else:
            # add one empty
            self.add_leg_action_weapon()
        if img:
            px = QPixmap(img).scaled(100, 100, Qt.KeepAspectRatio)
            self.image_label.setPixmap(px)
            self.image_path = img
        else:
            self.image_label.setText("No Image")
            self.image_path = None

    def save_monster(self):
        name = self.name_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Error", "Name required")
            return

        previous = self.store.get(self.current_monster)
        if not isinstance(previous, dict):
            previous = {}
        spells = {}
        for entry in self.spell_entries:
            spell = entry["combo"].currentText().strip()
            if spell:
                count = entry["count"].value()
                old = previous.get("spells", {}).get(spell)
                spells[spell] = [count, *old[1:]] if isinstance(old, list) and len(old) > 1 else count

        multiAttack = {}
        for entry in self.multi_entries:
            weapon = entry["combo"].currentText().strip()
            if weapon:
                count = entry["count"].value()
                multiAttack[weapon] = count

        mod_dict = {k: v.value() for k, v in self.mods.items()}
        turn_factors = {k: v.value() for k, v in self.tf_inputs.items()}
        weapon_list = []
        for w in self.weapon_widgets:
            if not w["name"].text().strip():
                QMessageBox.warning(self, "Check weapon", "Enter a weapon name or remove the row.")
                return
            dice_str = w["dice_type"].currentText()
            dice_int = int(dice_str[1:])
            weapon_list.append({
                **w.get("original", {}),
                "name": w["name"].text(),
                "attackType": w["type"].currentText(),
                "range": w["range"].value(),
                "attackMod": w["attack_mod"].value(),
                "diceType": [dice_int] + [s for _, s in w.get("extra_dice", [])],
                "diceCount": [w["dice_count"].value()] + [n for n, _ in w.get("extra_dice", [])],
                "dmgMod": w["damage_mod"].value()
            })
            types = list(weapon_list[-1].get("damageTypes") or [""] * len(weapon_list[-1]["diceType"]))
            types[0] = w["damage_type"].currentText().replace("Untyped", "")
            if any(types):
                weapon_list[-1]["damageTypes"] = types
            else:
                weapon_list[-1].pop("damageTypes", None)
        embedded = {item["name"]: item for item in previous.get("legActions", [0, []])[1]
                    if isinstance(item, dict) and "name" in item}
        selected = [entry["combo"].currentText() for entry in self.leg_action_weapon_inputs]
        leg_action = [self.leg_actions_input.value(),
                      [embedded.get(label, label) for label in selected if label and label != "None"]]
        
        data = {
            **previous,
            "name": name,
            "cr": self.cr_input.text().strip(),
            "ac": self.ac_input.value(),
            "hp": self.hp_input.value(),
            "speed": self.speed_input.value(),
            "modDict": mod_dict,
            "turnFactors": turn_factors,
            "weaponList": weapon_list,
            "size": self.size_input.value(),
            "spells": spells,
            "spellAttackMod": self.spell_mod_input.value(),
            "multiAttack": multiAttack,
            "legRes": self.leg_res_input.value(),
            "legActions": leg_action,
            "image": getattr(self, "image_path", None)
        }

        if name != self.current_monster and name in self.store.monsters:
            QMessageBox.warning(self, "Name in use", "Choose a different monster name.")
            return
        if not (weapon_list or spells) and "weaponList" not in previous:
            QMessageBox.warning(self, "Check monster", "Add a weapon or spell for combat.")
            return
        error = catalog_errors({name: data}).get(name)
        if error:
            QMessageBox.warning(self, "Check monster", error)
            return
        if not self._confirm_replace(name):
            return
        # Keep the original when saving under a new name. Saved encounters refer to it.
        try:
            self.store.upsert(name, data)
        except OSError as exc:
            QMessageBox.warning(self, "Cannot save monster", str(exc))
            return
        self.current_monster = name
        self.validation_label.hide()
        self.repair_only.setChecked(False)
        self.user_only.setChecked(False)
        self.search_input.clear()
        self.all_names = self.store.get_names()
        self.filter_monsters()
        self.list_widget.setCurrentRow(self.all_names.index(name))
        QMessageBox.information(self, "Saved", f"{name} is available in encounters.")

    def add_bundled_monsters(self):
        try:
            bundled = MonsterStore(_root / "actors" / "savedObjs" / "monsters.json")
            missing = {name: bundled.get(name) for name in bundled.get_playable_names()
                       if bundled.is_user_generated(name) and name not in self.store.monsters}
            if not missing:
                QMessageBox.information(self, "Monster catalog", "No missing user-generated monsters.")
                return
            if QMessageBox.question(
                    self, "Add monsters?",
                    f"Add {len(missing)} user-generated monsters from the app? "
                    "Existing monsters will be kept, including any with matching names.",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            self.store._commit({**self.store.monsters, **missing})
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Cannot add monsters", str(exc))
            return
        self.refresh()

    def delete_shown_user_generated(self):
        if not self.user_only.isChecked():
            return
        names = [self.list_widget.item(i).text() for i in range(self.list_widget.count())]
        if not names or QMessageBox.question(
                self, "Delete user-generated monsters?",
                f"Delete all {len(names)} user-generated monsters shown? "
                "Saved encounters may still refer to them.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.delete_user_generated(names)
        except OSError as exc:
            QMessageBox.warning(self, "Cannot delete monsters", str(exc))
            return
        self.refresh()

    def delete_selected(self):
        name = self.list_widget.currentItem().text() if self.list_widget.currentItem() else None
        if not name:
            return

        if QMessageBox.question(
                self, "Delete monster?", f"Delete {name}? Saved encounters may still refer to it.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return

        try:
            self.store.delete(name)
        except OSError as exc:
            QMessageBox.warning(self, "Cannot delete monster", str(exc))
            return
        self.refresh()

    def read_monster_from_text(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Read Monster from Text")
        layout = QVBoxLayout()
        text_edit = QTextEdit()
        layout.addWidget(text_edit)
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(lambda: self.save_monster_text(dialog, text_edit))
        layout.addWidget(save_btn)
        dialog.setLayout(layout)
        dialog.exec_()

    def save_monster_text(self, dialog, text_edit):
        text = text_edit.toPlainText()
        if not text.strip():
            QMessageBox.warning(self, "Error", "Text is empty")
            return
        try:
            monster = buildMonsterFromString(text).monster
            if not self._confirm_replace(monster.name):
                return
            self.store.dump_monster(monster)
        except Exception as exc:
            QMessageBox.warning(self, "Cannot import monster", str(exc))
            return
        self.all_names = self.store.get_names()
        self.filter_monsters()
        QMessageBox.information(self, "Saved", f"Monster '{monster.name}' saved.")
        dialog.accept()
