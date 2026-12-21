"""Opt-in DM guide and private editable campaign stores."""
import json
import os
import re
import sys
from pathlib import Path

from PyQt5.QtCore import QEvent, QIODevice, QSaveFile, Qt
from PyQt5.QtWidgets import (
    QComboBox, QHBoxLayout, QMessageBox, QPlainTextEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget,
)

HERE = Path(__file__).resolve().parent


def working_copy(destination):
    destination.mkdir(exist_ok=True, parents=True)
    for name in ("encounters.json", "monsters.json", "newChars.json"):
        target = destination / name
        if target.exists():
            continue
        data = json.loads((HERE / "data" / name).read_text(encoding="utf-8"))
        if name != "encounters.json":
            for actor in data.values():
                actor["image"] = str(HERE / "tokens" / Path(actor["image"]).name)
        with target.open("x", encoding="utf-8") as stream:
            json.dump(data, stream, indent=2)
    return destination


class Guide(QWidget):
    def __init__(self, window, destination):
        super().__init__()
        self.window = window
        self.pages = QComboBox()
        self.fights = QComboBox()
        self.reader = QTextBrowser()
        self.reader.setOpenLinks(False)
        self.reader.document().setDocumentMargin(20)
        self.log_path = destination / "log.md"
        self.notes = QPlainTextEdit()
        self.notes.setPlainText(self.log_path.read_text(encoding="utf-8") if self.log_path.exists()
                                else self.read("log"))
        self.save_button = QPushButton("Save campaign log")
        self.save_button.clicked.connect(self.save_log)
        self.pages.addItem("Campaign overview", self.read("README"))
        cards = self.read("data/cards")
        trials = self.read("trials")
        for chapter in ("01-opening", "02-north", "03-finale"):
            sections = re.split(r"(?m)^## (?=\d\d ·)", self.read(chapter))
            self.pages.addItem(sections[0].splitlines()[0].strip("# "), sections[0])
            for section in sections[1:]:
                code = section[:2]
                stats = [line for line in trials.splitlines() if line.startswith("|" + code)]
                summary = "\n".join(trials.splitlines()[4:6] + stats)
                enemies = "".join("## " + part for part in cards.split("## ") if part.startswith(code))
                self.pages.addItem(section.splitlines()[0], "## " + section + "\n\n### Stock trials out of 100\n\n"
                                   + summary + "\n\nThese are fresh Fighter benchmarks. See Rebuild and tuning "
                                   "before using printed HP at the table.\n\n" + enemies)
        for title, stem in (("Combat trials", "trials"), ("Enemy cards", "data/cards"),
                            ("Rebuild and tuning", "RUNBOOK")):
            self.pages.addItem(title, self.read(stem))
        self.pages.addItem("Campaign log")
        self.fights.addItems(sorted(window.encounter_store.encounters))
        button = QPushButton("Open in Encounter Builder")
        button.clicked.connect(self.open_fight)
        controls = QHBoxLayout()
        controls.addWidget(self.fights, 1)
        controls.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.pages)
        layout.addWidget(self.reader)
        layout.addWidget(self.notes)
        layout.addWidget(self.save_button)
        layout.addLayout(controls)
        self.pages.currentIndexChanged.connect(self.show_page)
        self.show_page()
        window.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Close and self.notes.document().isModified():
            self.save_log()
            if self.notes.document().isModified():
                event.ignore()
                return True
        return super().eventFilter(watched, event)

    @staticmethod
    def read(stem):
        return (HERE / (stem + ".md")).read_text(encoding="utf-8-sig")

    def show_page(self):
        editing = self.pages.currentData() is None
        self.notes.setVisible(editing)
        self.save_button.setVisible(editing)
        self.reader.setVisible(not editing)
        if editing:
            return
        self.reader.setMarkdown(self.pages.currentData())
        self.reader.verticalScrollBar().setValue(0)
        prefix = self.pages.currentText()[:2]
        if prefix.isdigit():
            index = self.fights.findText(prefix + "A", Qt.MatchStartsWith)
            if index >= 0:
                self.fights.setCurrentIndex(index)

    def save_log(self):
        output = QSaveFile(str(self.log_path))
        data = self.notes.toPlainText().encode("utf-8")
        if not output.open(QIODevice.WriteOnly) or output.write(data) != len(data) or not output.commit():
            QMessageBox.warning(self, "Wrath", output.errorString())
            return
        self.notes.document().setModified(False)
        self.window.show_status("Campaign log saved.")

    def open_fight(self):
        builder = self.window.encounter_builder
        name = self.fights.currentText()
        if name not in self.window.encounter_store.encounters:
            QMessageBox.warning(self, "Wrath", "Encounter removed from this campaign.")
            return
        builder.enc_search.clear()
        builder.update_enc_list()
        item = builder.enc_list.findItems(name, Qt.MatchExactly)[0]
        builder.enc_list.setCurrentItem(item)
        builder.edit_encounter()
        self.window.tabs.setCurrentWidget(builder)


def open_campaign(window_class, destination=None):
    if destination is None:
        if getattr(sys, "frozen", False):
            destination = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DMSim" / "Wrath"
        else:
            destination = HERE / "play"
    window = window_class(working_copy(destination))
    window.setWindowTitle("DMSim | Wrath of the Lich King")
    guide = Guide(window, destination)
    window.tabs.addTab(guide, "Wrath")
    window.tabs.setCurrentWidget(guide)
    return window
