"""Compact, read-only initiative cards. Only DM cards receive actor objects."""
from PyQt5.QtCore import Qt, QSize
from PyQt5.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)


class InitiativeCard(QFrame):
    def __init__(self, position, public):
        super().__init__()
        self.setObjectName('initiative')
        self.setProperty('current', position == 0)
        self.setFixedHeight(58)
        self.setMinimumWidth(48 if public else 118)
        self.setMaximumWidth(66 if public else 200)
        row = QHBoxLayout(self)
        row.setContentsMargins(5, 3, 5, 3)
        row.setSpacing(5)
        self.icon = QLabel()
        self.icon.setFixedSize(34, 34)
        self.icon.setAlignment(Qt.AlignCenter)
        row.addWidget(self.icon)
        if public:
            return
        self.role = QLabel('NOW' if not position else 'NEXT' if position == 1 else f'+{position}')
        self.role.setObjectName('role')
        self.name = QLabel()
        self.name.setTextFormat(Qt.PlainText)
        self.name.setObjectName('name')
        self.hp = QLabel()
        self.full_name = ''
        col = QVBoxLayout()
        col.setSpacing(0)
        for field in (self.role, self.name, self.hp):
            field.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            col.addWidget(field)
        row.addLayout(col, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'name'):
            self._elide()

    def _elide(self):
        self.name.setText(self.name.fontMetrics().elidedText(
            self.full_name, Qt.ElideMiddle, self.name.width()))

    def describe(self, actor, initiative):
        self.full_name = actor.name
        self._elide()
        self.hp.setText(f'{max(0, int(actor.health))}/{int(actor.maxHealth)} HP')
        details = f'{self.role.text()} · {actor.name} · {self.hp.text()} · Initiative {initiative}'
        self.setAccessibleName(details)
        self.setToolTip(details)


class TurnOrderWidget(QScrollArea):
    def __init__(self, public=False):
        super().__init__()
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setFrameShape(QFrame.NoFrame)
        self.setStyleSheet("""
            QFrame#initiative { border: 1px solid rgba(128,150,175,90);
                border-radius: 6px; background: rgba(128,150,175,20); }
            QFrame#initiative[current="true"] {
                border: 1px solid #329575; background: rgba(41,164,127,42); }
            QFrame#initiative QLabel { background: transparent; font-size: 12px;
                padding: 0px; border: none; }
            QFrame#initiative QLabel#role { font-weight: 600; font-size: 10px; }
            QFrame#initiative QLabel#name { font-weight: 600; font-size: 13px; }
        """)
        self.box = QWidget()
        self.setWidget(self.box)
        row = QHBoxLayout(self.box)
        row.setSpacing(5)
        row.setContentsMargins(3, 2, 3, 2)
        row.setAlignment(Qt.AlignLeft)
        self.cards = [InitiativeCard(i, public) for i in range(6)]
        for card in self.cards:
            row.addWidget(card)
            card.hide()

    def sizeHint(self):
        return QSize(860, 79)

    def minimumSizeHint(self):
        return QSize(130, 65)

    def applyFonts(self, textScale):
        font = self.font()
        font.setPointSize(textScale.size(textScale.MD))
        self.setFont(font)

    def update_icons(self, pixmaps):
        for i, card in enumerate(self.cards):
            card.setVisible(i < len(pixmaps))
            if i < len(pixmaps):
                icon = card.icon
                icon.setPixmap(pixmaps[i].scaled(icon.size(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))

    def show_order(self, actors, initiatives, pixmaps):
        self.update_icons(pixmaps)
        for actor, card in zip(actors, self.cards):
            card.describe(actor, initiatives[actor])
