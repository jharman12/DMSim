"""Combat action controls and spell slot display."""
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont, QStandardItem, QStandardItemModel
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from App.attack_targets import AttackTargets
from App.combat_log import TurnLogWidget
from App.turn_status import TurnStatus


def set_font(widget, size, weight=QFont.Normal, monospace=False):
    if monospace:
        font = QFont("Consolas")
    else:
        font = widget.font()

    font.setPointSize(size)
    font.setWeight(weight)
    widget.setFont(font)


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


class TurnActionPanel(QWidget):
    def __init__(self):
        super().__init__()
        self._textScale = None
        self._active = False
        self._has_bonus = False
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(6, 6, 6, 4)
        main_layout.setSpacing(6)
        self.status = TurnStatus()
        main_layout.addWidget(self.status)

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

        action_group = QWidget()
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
        self.attack_targets = AttackTargets()
        action_group_layout.addWidget(self.attack_targets)

        self.move_Action_layout = QHBoxLayout()
        self.move_input = QPushButton('Move')
        self.move_input.setToolTip("Move the current actor to the highlighted hex on the map")
        self.move_Action_layout.addWidget(self.move_input)
        self.take_turn_button = QPushButton("Take Turn")
        self.take_turn_button.setToolTip("Execute the selected action for the current actor")
        self.take_turn_button.setProperty("class", "primary")
        self.move_Action_layout.addWidget(self.take_turn_button)
        action_group_layout.addLayout(self.move_Action_layout)

        action_group_layout.addStretch()
        bonus_group = QWidget()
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

        bonus_group_layout.addStretch()
        self.pages = QTabWidget()
        self.pages.setDocumentMode(True)
        self.pages.tabBar().setDrawBase(False)
        self.pages.tabBar().setExpanding(True)
        self.pages.setStyleSheet("""
            QTabBar::tab { min-width: 50px; padding: 6px 8px; }
            QTabBar::tab:disabled { color: #8794a1; }
            QComboBox { min-height: 20px; }
            QPushButton { min-height: 21px; padding: 4px 7px; }
        """)
        self.pages.addTab(action_group, "Action")
        self.pages.addTab(bonus_group, "Bonus")
        self.pages.addTab(spell_pane, "Slots")
        self.pages.setTabEnabled(1, False)
        self.pages.setTabEnabled(2, False)
        main_layout.addWidget(self.pages, 1)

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


    def applyFonts(self, textScale):
        self._textScale = textScale
        set_font(self.status.name, textScale.size(textScale.MD), QFont.Bold)
        set_font(self.status.hp, textScale.size(textScale.SM))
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
        self.attack_targets.setEnabled(active)
        self._active = active
        self.action_dropdown.setEnabled(active)
        self.select_target_button.setEnabled(active)
        self.move_input.setEnabled(active and self.action_dropdown.currentText() != "dash")
        self.take_turn_button.setEnabled(active)
        self.enable_bonus(active and self._has_bonus)
        self.endTurnButton.setEnabled(active)

    def enable_bonus(self, enabled):
        for widget in (self.bonus_action_dropdown, self.select_bonus_target_button,
                       self.bonus_take_turn_button):
            widget.setEnabled(enabled)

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
        manual = sorted(getattr(actor, "manual_spells", ()))
        if manual:
            label = QLabel("Manual or partial\n" + ", ".join(manual))
            label.setWordWrap(True)
            label.setTextFormat(Qt.PlainText)
            self.spell_slot_layout.addWidget(label)

        if getattr(actor, 'is_player', False):
            # --- Player: show spell slots by level ---
            slot_data = actor.spellSlots
            maxSlots = actor.maxSpellSlots

            for level in sorted(slot_data.keys()):
                if level == '0':
                    continue
                max_slots = maxSlots[level]
                remaining = slot_data[level]
                if not max_slots and not remaining:
                    continue

                lbl = QLabel(f"Level {level}")
                set_font(lbl, self._textScale.size(self._textScale.SM), QFont.Bold)
                self.spell_slot_layout.addWidget(lbl)

                row = QHBoxLayout()
                row.setSpacing(4)
                self.spell_slot_widgets[level] = []

                for i in range(max(max_slots, remaining)):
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

                convert = getattr(self, "convert_sorcery_slot", None)
                if convert and remaining and "Sorcery Points" in getattr(actor, "resources", {}):
                    missing = actor.resource_max["Sorcery Points"] - actor.resources["Sorcery Points"]
                    if missing:
                        button = QPushButton(f"Convert to {min(missing, int(level))} SP")
                        button.setToolTip("Spend one slot to recover Sorcery Points")
                        button.clicked.connect(lambda _, tier=int(level): convert(actor, tier))
                        row.addWidget(button)

                row.addStretch()
                self.spell_slot_layout.addLayout(row)

        else:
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

        self.pages.setTabEnabled(2, self.spell_slot_layout.count() > 0)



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
        self.pages.blockSignals(True)
        self.pages.setCurrentIndex(0)
        self.pages.blockSignals(False)
        self.status.refresh(actor)

        # Show/hide restrained indicator
        restrained = getattr(actor, 'restrained', [])
        if restrained:
            self.set_restrained(restrained[0], restrained[1])
        else:
            self.clear_restrained()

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
        self.action_dropdown.addHeader('Other')
        for item in actions:
            self.action_dropdown.addItemToGroup(item, data=item)

        # ---- Bonus action dropdown ----
        self.bonus_action_dropdown.clear()
        b_names = [x.name for x in bonus_choices]
        self._has_bonus = bool(b_names)
        self.pages.setTabEnabled(1, self._has_bonus)
        self.pages.setTabToolTip(1, "Bonus actions" if self._has_bonus else "No bonus actions available")
        self.enable_bonus(self._has_bonus)
        self.bonus_targets_label.clear()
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

        if getattr(turnChoice, 'action_type', 'action') == 'bonus_action':
            self.bonus_action_dropdown.setCurrentText(turnChoice.name)
        if action_choices:
            names = [choice.name for choice in action_choices]
            self.action_dropdown.setCurrentText(
                turnChoice.name if turnChoice.name in names else names[0])
        self.targets_label.setText(", ".join(map(str, turnChoice.targets)))
