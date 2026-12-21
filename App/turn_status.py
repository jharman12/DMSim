"""Read-only summary of the active combatant's turn resources."""
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QProgressBar, QSizePolicy,
    QVBoxLayout, QWidget,
)


class TurnStatus(QWidget):
    def __init__(self):
        super().__init__()
        body = QVBoxLayout(self)
        body.setContentsMargins(4, 2, 4, 2)
        body.setSpacing(5)
        top = QHBoxLayout()
        self.name = QLabel("Awaiting initiative")
        self.name.setTextFormat(Qt.PlainText)
        self.name.setWordWrap(True)
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.hp = QLabel()
        top.addWidget(self.name, 1)
        top.addWidget(self.hp)
        body.addLayout(top)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet(
            "QProgressBar { border: none; border-radius: 3px; background: rgba(130,145,155,65); }"
            "QProgressBar::chunk { border-radius: 3px; background: #329575; }")
        body.addWidget(self.bar)
        self.details = QLabel()
        self.details.setTextFormat(Qt.PlainText)
        self.details.setWordWrap(True)
        self.details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.details.hide()
        body.addWidget(self.details)
        grid = QGridLayout()
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(2)
        body.addLayout(grid)
        self.values = {}
        for column, title in enumerate(("Action", "Bonus", "Reaction", "Movement")):
            label = QLabel(title)
            value = QLabel("—")
            for row, item in enumerate((label, value)):
                item.setProperty("resource", True)
                item.setAlignment(Qt.AlignCenter)
                grid.addWidget(item, row, column)
            grid.setColumnStretch(column, 1)
            self.values[title] = value
        self.setStyleSheet("""
            QLabel[resource] { font-size: 13px; }
            QLabel[state] { font-weight: 600; border-radius: 4px; padding: 2px; }
            QLabel[state="ready"] { background-color: rgba(41, 164, 127, 48); }
            QLabel[state="spent"] { background-color: rgba(144, 151, 161, 40); }
        """)

    def _value(self, key, text, available, hint):
        label = self.values[key]
        label.setText(text)
        label.setAccessibleName(f"{key} {text}")
        label.setToolTip(hint)
        state = "ready" if available else "spent"
        if state != label.property("state"):
            label.setProperty("state", state)
            label.style().unpolish(label)
            label.style().polish(label)

    def refresh(self, actor):
        if actor is None:
            return
        self.name.setText(actor.name)
        current, maximum = int(actor.health), int(actor.maxHealth)
        temporary = getattr(actor, 'temp_hp', 0)
        self.hp.setText(f"{current} / {maximum} HP" + (f" +{temporary} temp" if temporary else ""))
        limits = getattr(actor, 'resource_max', {})
        details = [f"{name.replace('_', ' ').title()} {value}/{limits.get(name, value)}"
                   for name, value in getattr(actor, 'resources', {}).items()]
        details.extend(f"{effect.name} ({effect.remaining})"
                       for effect in getattr(actor, 'effects', []))
        if getattr(actor, 'active_form', None):
            details.insert(0, actor.active_form)
        if getattr(actor, 'totem', None):
            details.append(f"{actor.totem.name} ({actor.totem.remaining})")
        self.details.setText(" · ".join(details))
        self.details.setVisible(bool(details))
        self.bar.setRange(0, max(1, maximum))
        self.bar.setValue(max(0, min(current, maximum)))
        for key, field, title in (("Action", "hasAction", "Action"),
                                  ("Bonus", "hasBonusAction", "Bonus action"),
                                  ("Reaction", "reaction", "Reaction")):
            ready = bool(getattr(actor, field, True))
            self._value(key, "Ready" if ready else "Used", ready,
                        title + (" available" if ready else " already used"))
        speed = max(0, int(actor.speed))
        total = int(getattr(actor, "maxSpeed", speed))
        if getattr(actor, "restrained", None):
            speed = 0
        self._value("Movement", f"{speed}/{total} ft", speed > 0,
                    f"{speed} feet remaining out of {total}")
