"""Turn history and drill-down for engine log messages."""
import re

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (
    QFrame, QLabel, QMenu, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)


COLORS = {
    "attack": "#8acaff", "damage": "#ff9991", "healing": "#80dfad",
    "roll": "#ebcb93", "info": "#d1d9e1",
}


def message_kind(text):
    if " is healing " in text or " regains " in text:
        return "healing"
    if " is doing " in text or " damage" in text or " has died" in text:
        return "damage"
    if text.startswith(("Action:", "Rolling to Hit")) or any(
        term in text for term in (" hits against ", " misses against ", " reaction against ")
    ):
        return "attack"
    return "info"


def message_label(text, kind):
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setText(text)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    label.setProperty("eventKind", kind)
    label.setStyleSheet(f"color: {COLORS[kind]}; font-size: 15px; background: transparent;")
    return label


class RollDetails(QWidget):
    """Keep the engine's original dice values available without cluttering outcomes."""

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.toggle = QPushButton("Show rolls")
        self.toggle.setStyleSheet(
            "text-align: left; color: #ebcb93; background: #252330; padding: 3px 6px;"
        )
        self.toggle.setCheckable(True)
        self.toggle.toggled.connect(self._display)
        layout.addWidget(self.toggle)
        self.detail = message_label("", "roll")
        self.detail.hide()
        layout.addWidget(self.detail)

    def append(self, line):
        previous = self.detail.text()
        self.detail.setText(f"{previous}\n{line}" if previous else line)

    def _display(self, expanded):
        self.toggle.setText("Hide rolls" if expanded else "Show rolls")
        self.detail.setVisible(expanded)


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
        self._rolls = None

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
        text = text.strip()
        headline, _, detail = text.partition("\n")
        headline = headline.rstrip()
        if re.match(r"^\d+d\d+: ", text):
            self._add_roll(text)
            return
        if detail and (headline.startswith("Rolling to Hit") or headline.endswith(" save:")):
            if headline.startswith("Rolling to Hit"):
                self._add_roll(detail.strip())
                self._content_layout.insertWidget(
                    self._content_layout.count() - 1, message_label(headline, "attack"))
            else:
                total = detail.rsplit("=", 1)[-1].strip()
                self._content_layout.addWidget(message_label(f"{headline} {total}", "attack"))
                self._rolls = None
                self._add_roll(detail.strip())
            return
        self._rolls = None
        self._content_layout.addWidget(message_label(text, message_kind(text)))

    def _add_roll(self, text):
        if self._rolls is None:
            self._rolls = RollDetails()
            self._content_layout.addWidget(self._rolls)
        self._rolls.append(text)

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
            lbl = message_label(text, message_kind(text))
            self._layout.insertWidget(self._layout.count() - 1, lbl)
        QTimer.singleShot(0, self._scroll_to_bottom)

    def truncate_after_serial(self, serial: int):
        """Remove all groups with serial >= `serial`."""
        to_remove = [g for g in self._groups if g.serial >= serial]
        for g in to_remove:
            self._groups.remove(g)
            self._layout.removeWidget(g)
            g.hide()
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
                QTimer.singleShot(0, self._reveal_highlight)
                break

    def _reveal_highlight(self):
        if self._highlighted_group:
            self._scroll.ensureWidgetVisible(self._highlighted_group)

    def clear_highlights(self):
        if self._highlighted_group:
            self._highlighted_group.highlight(False)
            self._highlighted_group = None

    def clear(self):
        while self._layout.count() > 1:  # Leave the trailing stretch.
            widget = self._layout.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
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
