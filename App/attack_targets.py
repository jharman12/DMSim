"""Weapon targeting rows. Coordinates stay in attack order even during edits."""
from functools import partial

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QFontMetrics
from PyQt5.QtWidgets import QGridLayout, QPushButton, QSizePolicy, QWidget


class AttackTargets(QWidget):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.slots = []
        self.active = None
        self.rows = []
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(4)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        self.same = QPushButton("Same target")
        self.same.setToolTip("Assign the same creature to every attack")
        self.same.clicked.connect(self.repeat)
        self.clear_all = QPushButton("Clear targets")
        self.clear_all.clicked.connect(self.clear)
        self.setStyleSheet("""
            QPushButton { padding: 3px 6px; min-height: 19px; }
            QPushButton:checked { border: 1px solid #508acf;
                                   background: rgba(80, 138, 207, 42); }
        """)
        self.hide()

    def configure(self, count, slots=(), active=None):
        """Restore a partial selection or initialize a fresh weapon."""
        self.slots = (list(slots) + [None] * count)[:count]
        self.active = active if active in range(count) else self._next_empty()
        self.setVisible(bool(count))
        while len(self.rows) < count:
            i = len(self.rows)
            select = QPushButton()
            select.setCheckable(True)
            select.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            select.setStyleSheet('text-align: left;')
            select.clicked.connect(partial(self.edit, i))
            clear = QPushButton("×")
            clear.setAccessibleName(f"Clear attack {i + 1}")
            clear.setToolTip(clear.accessibleName())
            clear.setFixedWidth(30)
            clear.clicked.connect(partial(self.clear_one, i))
            self.grid.addWidget(select, i, 0, 1, 2)
            self.grid.addWidget(clear, i, 2)
            self.rows.append((select, clear))
        for i, (select, clear) in enumerate(self.rows):
            select.setVisible(i < count)
            clear.setVisible(i < count)
        self.grid.addWidget(self.same, count, 0)
        self.grid.addWidget(self.clear_all, count, 1, 1, 2)
        self.same.setVisible(count > 1)
        self.clear_all.setVisible(count > 1)

    def _next_empty(self):
        return self.slots.index(None) if None in self.slots else None

    @property
    def assigned(self):
        return [c for c in self.slots if c is not None]

    def edit(self, index):
        self.active = index
        self.changed.emit()

    def clear_one(self, index):
        self.slots[index] = None
        self.edit(index)

    def clear(self):
        self.slots = [None] * len(self.slots)
        self.edit(0)

    def repeat(self):
        # When editing a filled row, use its current occupant as the source.
        source = self.slots[self.active] if self.active is not None else None
        if source is None:
            source = self.assigned[0]
        self.slots = [source] * len(self.slots)
        self.active = None
        self.changed.emit()

    def assign(self, coord):
        if self.active is None:
            # The generic Select Target command starts a new sequence.
            self.slots = [None] * len(self.slots)
            self.active = 0
        self.slots[self.active] = coord
        self.active = self._next_empty()
        self.changed.emit()

    def refresh_rows(self, occupants):
        labels = []
        for i, coord in enumerate(self.slots):
            select, clear = self.rows[i]
            name = getattr(occupants.get(coord), 'name', 'Choose on map')
            label = f"Attack {i + 1}: {name}"
            labels.append(label)
            select.setAccessibleName(label)
            select.setToolTip(f"{label} · Click to change")
            select.setText(QFontMetrics(select.font()).elidedText(label, Qt.ElideRight, 205))
            select.setChecked(i == self.active)
            clear.setEnabled(coord is not None)
        self.same.setEnabled(bool(self.assigned))
        self.clear_all.setEnabled(bool(self.assigned))
        return '\n'.join(labels)
