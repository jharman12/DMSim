"""A seeded trial per specialization tests execution, not balance."""

import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model.character_builder import EXAMPLES, PRESETS, quick_build
from model.monster import createMonsterList
from model.player import createPartyList
from model.Simulation.encounterSim import Encounter


class CampaignTrials(unittest.TestCase):
    @patch.object(Encounter, "printEncounterStats")
    def test_three_ogres(self, _report):
        self.addCleanup(random.setstate, random.getstate())
        self.addCleanup(np.random.set_state, np.random.get_state())
        ogres = createMonsterList(["Ogre"] * 3, str(ROOT / "actors" / "savedObjs") + os.sep)
        with tempfile.TemporaryDirectory() as folder:
            for level in (5, 17):
                presets = {key: dict(quick_build(key, level), name=key) for key in PRESETS}
                roster = {**presets, **EXAMPLES} if level == 5 else presets
                (Path(folder) / "newChars.json").write_text(json.dumps(roster))
                players = createPartyList(list(roster), folder + os.sep)
                self.assertEqual(len(players), len(roster))
                parties = [[actor] for actor in players[: len(presets)]]
                if level == 5:
                    parties.append(players[len(presets) :])
                for i, party in enumerate(parties):
                    with self.subTest(level=level, party=[p.name for p in party]):
                        random.seed(100 * level + i)
                        np.random.seed(100 * level + i)
                        trial = Encounter(party, [], ogres, 1, max_rounds=100)
                        self.assertIn(trial.winners[0][2], ("Party", "Enemy"))
                        self.assertEqual(len(trial.combatStats[0]["party_stats"]), len(party))
                        for member in party + ogres:
                            self.assertEqual(member.health, member.maxHealth)
