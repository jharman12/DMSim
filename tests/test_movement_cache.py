"""Check movement validation and the terrain-only distance cache."""
import copy
import pickle
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import SimController
from engine.size_utils import compute_footprint
from engine.targeting import _bfs_cost_from
from model.map import Map


class MovementTests(unittest.TestCase):
    def setUp(self):
        self.board = Map(20, [], [])
        self.actor = SimpleNamespace(speed=5, name='Test', size='Medium')
        self.coords = self.board._coord_list
        self.board.arrayCenters[self.coords[0]] = self.actor

    def test_rejection_preserves_board_speed_and_signals(self):
        controller = SimController(SimpleNamespace(map=self.board))
        events = []
        controller.actor_moved.connect(lambda *args: events.append(args))
        dest = next(i for i in range(len(self.coords)) if self.board.distanceCalc(0, i) == 2)
        before = self.board.arrayCenters.copy()
        distance, moves = controller.move_actor(self.actor, self.coords[dest], dest)
        self.assertEqual(self.board.arrayCenters, before)
        self.assertEqual((distance, self.actor.speed, events), (0, 5, []))
        self.assertNotIn(dest, moves)
        self.board.dashActor(self.actor, self.coords[dest])
        self.assertIs(self.board.arrayCenters[self.coords[dest]], self.actor)

    def test_occupied_and_wall_footprints_rejected(self):
        dest = self.coords[self.board.neighbors(self.coords[0])[0]]
        self.board.arrayCenters[dest] = object()
        self.assertFalse(self.board.moveActor(self.actor, dest))
        self.board.arrayCenters[dest] = ''
        self.actor.size = 'Large'
        footprint = compute_footprint(dest, 'Large', self.board)
        self.board.walls.add(next(c for c in footprint if c not in (dest, self.coords[0])))
        before = self.board.arrayCenters.copy()
        self.assertFalse(self.board.moveActor(self.actor, dest))
        self.assertEqual(self.board.arrayCenters, before)

    def test_crowded_dash_lands_within_budget(self):
        # Block all close landing neighbors, leaving tempting over-budget hexes.
        target = (2, 6)
        for coord in [target, (2, 2), (1, 1), (1, 3), (2, 0)]:
            self.board.arrayCenters[coord] = object()
        self.board.dashActor(self.actor, target)
        self.assertNotEqual(self.actor._anchor_coord, self.coords[0])
        self.assertLessEqual(self.board.doubledHeight(self.coords[0], self.actor._anchor_coord), 2)

    def test_walls_occupancy_and_rebuild(self):
        baseline = _bfs_cost_from(0, self.board)
        self.board.arrayCenters[self.coords[1]] = object()
        self.assertIs(_bfs_cost_from(0, self.board), baseline)
        self.board.walls.add(self.coords[1])
        changed = _bfs_cost_from(0, self.board)
        self.assertNotIn(1, changed)
        self.assertEqual(changed, _bfs_cost_from(0, self.board, ignore_occupants=False))
        self.board.walls = set()
        self.assertEqual(_bfs_cost_from(0, self.board), baseline)
        previous = _bfs_cost_from(0, self.board)
        self.board._rebuild_coord_cache()
        self.assertIsNot(_bfs_cost_from(0, self.board), previous)

    def test_bounded_and_excluded_from_saves_and_undo(self):
        for i in range(20):
            _bfs_cost_from(i, self.board)
        self.assertLessEqual(len(self.board._terrain_distances[1]), 16)
        for restored in (copy.deepcopy(self.board), pickle.loads(pickle.dumps(self.board))):
            self.assertFalse(hasattr(restored, '_terrain_distances'))
            self.assertEqual(_bfs_cost_from(0, restored), _bfs_cost_from(0, self.board))


if __name__ == '__main__':
    unittest.main()
