"""Offline pack, guide and Encounter Builder smoke test. Run with Python."""
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from build import HERE, cards, compile_pack

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(HERE.parents[1]))
from App.main import MainWindow, QApplication, Qt
from PyQt5.QtGui import QPixmap
from Campaigns.Wrath.guide import open_campaign, working_copy


def check():
    pack = compile_pack()
    for stem, expected in pack.items():
        assert json.loads((HERE / "data" / (stem + ".json")).read_text()) == expected, stem
    assert (HERE / "data/cards.md").read_text(encoding="utf-8") == cards(pack)
    roster = pack["encounters"]
    assert [n[:3] for n in roster] == [f"{i:02}{s}" for i in range(1, 18) for s in "AB"]
    assert {p["level"] for p in pack["newChars"].values()} == set(range(5, 21))
    assert compile_pack(1)["monsters"]["01A Scarlet Shield"]["hp"] > pack["monsters"]["01A Scarlet Shield"]["hp"]
    app = QApplication.instance() or QApplication([])
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        window = open_campaign(MainWindow, root)
        guide = window.tabs.currentWidget()
        builder = window.encounter_builder
        loaded = []
        builder.start_callback = loaded.append
        assert guide.pages.count() == 25
        guide.pages.setCurrentText("Campaign log")
        guide.notes.appendPlainText("Ashbringer passed to Frost")
        guide.save_log()
        assert "Ashbringer passed to Frost" in (root / "log.md").read_text(encoding="utf-8")
        for i, (name, fight) in enumerate(roster.items()):
            section = guide.pages.findText(name[:2], Qt.MatchStartsWith)
            assert section >= 0, name
            guide.pages.setCurrentIndex(section)
            assert name in guide.reader.toPlainText(), name
            assert name.split(" - ")[1] in guide.pages.currentData().split("### Stock trials")[0], name
            guide.fights.setCurrentIndex(i)
            guide.open_fight()
            assert builder.get_current_data() == fight, name
            builder.load_encounter()
            controller = loaded.pop()
            encounter = controller.encounter
            assert all(not QPixmap(a.Image).isNull() for a in encounter.totalList)
            if i == 0:
                window.startEncounter(controller)
                assert len(window.map_window.map_view.character_items) == len(encounter.totalList)
                window.map_window.hide()
            assert [p.name for p in encounter.party2List] == fight["party"]
            assert [m.name for m in encounter.enemy2List] == fight["enemies"]
            assert Path(encounter.mapImage).is_file()
            assert len(encounter.party2List) == (3 if name[:3] in ("01A","02A") else
                                                 2 if name[:3] in ("01B","02B","03A") else 5)
        window.encounter_store.delete_encounter(name)
        working_copy(root)
        assert name not in json.loads((root / "encounters.json").read_text())
        assert name in roster
        window.deleteLater()
        app.processEvents()
    print("Verified 17 sessions, 34 editable fights, interactive actor lists and save isolation.")


if __name__ == "__main__":
    check()
