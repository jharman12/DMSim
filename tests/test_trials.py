"""Batch simulations must be independent of the visible session."""
import os
import unittest
from unittest.mock import patch
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from App import main as ui
from model.Simulation import encounterSim as sim
from model.map import Map
from engine import dice


class TrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = ui.QApplication.instance() or ui.QApplication([])

    def setUp(self):
        path = str(Path(__file__).resolve().parents[1] / "actors/savedObjs") + os.sep
        self.party = ui.createPartyList(["Adrel"], path)
        self.enemy = ui.createMonsterList(["Goblin"], path)
        silence = redirect_stdout(StringIO())
        silence.__enter__()
        self.addCleanup(silence.__exit__, None, None, None)

    def test_cancellation(self):
        calls = []
        with self.assertRaises(sim.SimulationCancelled):
            sim.Encounter(self.party, [], self.enemy, 10,
                          progress_callback=lambda n, total: calls.append(n),
                          cancelled=lambda: len(calls) > 0)
        self.assertEqual(calls, [1])

    def test_stall_guard_and_prepared_positions(self):
        grid = Map(20, self.party, self.enemy)
        grid.walls.add(next(c for c, occupant in grid.arrayCenters.items() if not occupant))
        snapshots = []

        def observe(actor, current, **kw):
            self.assertEqual(grid.walls, current.walls)
            self.assertIsNot(current, grid)
            self.assertEqual(current.party[0]._anchor_coord, self.party[0]._anchor_coord)
            snapshots.append(current)

        with patch.object(sim, "takeTurn", observe):
            result = sim.Encounter(self.party, [], self.enemy, 2, max_rounds=1, prepared_map=grid)
        self.assertEqual([s["winner"] for s in result.combatStats], ["Inconclusive"] * 2)
        self.assertEqual(len(snapshots), 4)
        self.assertIsNot(snapshots[0], snapshots[2])

    def test_worker_does_not_use_manual_dice_or_mutate_session(self):
        grid = Map(20, self.party, self.enemy)
        before = dict(grid.arrayCenters)
        dice.set_roll_provider(lambda *args: self.fail("Manual dice called by worker"))
        self.addCleanup(dice.clear_roll_provider)
        job = ui.SimulationJob((self.party, [], self.enemy), grid)
        job.start()
        job.wait()
        self.assertIsNone(job.error)
        self.assertEqual(len(job.result.combatStats), 10)
        self.assertEqual(grid.arrayCenters, before)
        for actor in self.party + self.enemy:
            self.assertTrue(actor.alive)
            self.assertEqual(actor.health, actor.maxHealth)
