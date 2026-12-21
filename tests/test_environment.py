"""Environmental rules use the same map in the controller and automated encounters."""
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

from controller import SimController
from engine import battlefield, combat, dice, environment, rules, special, tactics
from engine.size_utils import get_actor_anchor_index
from engine.targeting import calcMoveHexes
from model.Simulation import encounterSim
from model.map import Map
from model.monster import createMonsterList
from model.player import createPartyList
if __package__:
    from .test_combat_rules import DATA, arena
else:
    from test_combat_rules import DATA, arena


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        dice.set_roll_provider(lambda n, sides, *args: [1] * n)
        self.addCleanup(dice.clear_roll_provider)

    def test_sunlight_and_shade(self):
        for name, amount in [('Vampire', 20), ('Vampire Nightbringer', 10), ('Prince Valanar', 20)]:
            a, b, grid = arena(name)
            grid.environment['light'] = 'Sunlight'
            combat.begin_turn(a, grid)
            self.assertEqual(a.health, a.maxHealth - amount)
            roller = Mock(return_value=[12, 1])
            tactics.attack(a, b, grid, 0, True, roller)
            self.assertEqual(roller.call_args.args[0], 2)
            grid.terrain['Shade'] = {a._anchor_coord}
            self.assertFalse(environment.sun_penalty(a, grid))
            tactics.attack(a, b, grid, 0, True, roller)
            self.assertEqual(roller.call_args.args[0], 1)

    def test_lair_water_and_escape(self):
        a, b, grid = arena('Vampire Umbral Lord')
        grid.environment.update(lair=True, flight=False)
        grid.terrain['Running water'] = {a._anchor_coord}
        combat.begin_turn(a, grid)
        self.assertEqual((a.legRes, a.legActions), (4, 4))
        a.legRes -= 1
        rules.end_turn(a, grid)
        self.assertEqual(a.health, a.maxHealth - 20)
        combat.begin_turn(a, grid)
        self.assertEqual((a.legRes, a.legActions), (3, 4))
        combat.takeDmg(b, a, a.health, grid)
        self.assertFalse(a.escaped)
        a, b, grid = arena('Blood-Queen Lana’thel')
        combat.takeDmg(b, a, a.health, grid)
        self.assertTrue(a.escaped)
        self.assertFalse(a.alive)

    def test_darkvision_smoke_and_silence(self):
        a, b, grid = arena('Goblin', 'Guard')
        grid.environment['light'] = 'Darkness'
        self.assertTrue(environment.sees(a, b, grid))
        self.assertFalse(environment.sees(b, a, grid))
        self.assertTrue(tactics.attack(a, b, grid, 0, True)[2])
        grid.terrain['Smoke'] = {b._anchor_coord}
        self.assertFalse(environment.sees(a, b, grid))
        a, b, grid = arena('Bat')
        grid.terrain['Smoke'] = {b._anchor_coord}
        self.assertTrue(environment.sees(a, b, grid))
        grid.terrain['Silence'] = {a._anchor_coord}
        self.assertFalse(environment.sees(a, b, grid))
        a, b, grid = arena('Sylvanas Windrunner')
        for target in (a, b):
            grid.terrain['Silence'] = {target._anchor_coord}
            self.assertFalse(special.resolve(a, grid, 'Banshee Wail', b._anchor_coord))
            self.assertTrue(rules.available(a, 'Banshee Wail'))
        grid.terrain.clear()
        self.assertTrue(special.resolve(a, grid, 'Banshee Wail', b._anchor_coord))

    def test_wall_and_magical_darkness(self):
        a, b, grid = arena('Goblin', 'Guard')
        tactics.displace(a, b, 10, grid)
        line = list(environment.ray(grid, a._anchor_coord, b._anchor_coord))
        self.assertTrue(line)
        grid.walls.add(line[0])
        self.assertFalse(environment.sees(a, b, grid))
        self.assertFalse(tactics.attack(a, b, grid, 50, False)[0])
        grid.walls.clear()
        battlefield.add_zone(b, grid, dict(name='Veil', darkness=True, radius=5), b._anchor_coord)
        self.assertFalse(environment.sees(a, b, grid))
        a.environmentTraits['truesight'] = 60
        self.assertTrue(environment.sees(a, b, grid))

    def test_terrain_cost_and_budget(self):
        a, _, grid = arena('Guard')
        dest = next(i for i in grid.neighbors(a._anchor_coord) if not grid.arrayCenters[grid._coord_list[i]])
        c = grid._coord_list[dest]
        grid.terrain['Difficult ground'] = {c}
        a.speed = 5
        self.assertNotIn(dest, calcMoveHexes(a, grid))
        self.assertFalse(grid.moveActor(a, c))
        a.speed = 10
        self.assertIn(dest, calcMoveHexes(a, grid))
        ctrl = SimController(SimpleNamespace(map=grid))
        self.assertEqual(ctrl.move_actor(a, c, dest)[0], 1)
        self.assertEqual(a.speed, 0)
        self.assertTrue(grid.moveActor(a, grid._coord_list[grid.neighbors(c)[0]], forced=True, budget_hexes=1))

    def test_flight_swimming_climb_and_burrow(self):
        for name, speed in [('Owl', 60), ('Lady Deathwhisper', 40)]:
            a, b, grid = arena(name)
            combat.begin_turn(a, grid)
            self.assertEqual(a.speed, speed)
            grid.environment['flight'] = False
            environment.prepare(grid)
            self.assertEqual(a.speed, 5)
        for name, tile in [('Giant Spider', 'Climb'), ('Earth Elemental', 'Loose earth'),
                           ('Killer Whale', 'Running water')]:
            a, b, grid = arena(name)
            cells = {c for c in grid._coord_list if not grid.arrayCenters[c]}
            grid.terrain[tile] = cells
            combat.begin_turn(a, grid)
            c = next(iter(cells))
            self.assertEqual(environment.step_cost(a, grid, c), 1)
            self.assertGreater(environment.step_cost(b, grid, c), 1)
            self.assertGreater(len(calcMoveHexes(a, grid)), 1)

    def test_hidden_and_burning(self):
        a, b, grid = arena('Vampire Nightbringer')
        spec = a.bonuses[0]
        self.assertFalse(tactics.bonus(a, grid, spec))
        grid.environment['light'] = 'Dim'
        self.assertTrue(tactics.bonus(a, grid, spec))
        self.assertTrue(tactics.attack(a, b, grid, 0, True)[2])
        self.assertFalse(a.hidden)
        a, b, grid = arena('Onyxia')
        zone = a.specialActions['Pyroclastic Eruption']['leavesZone']
        battlefield.add_zone(a, grid, zone, b._anchor_coord)
        rules.end_turn(b, grid)
        self.assertIn('Burning', b.timedEffects)
        combat.begin_turn(b, grid)
        self.assertEqual(b.health, 999)
        grid.terrain['Running water'] = {b._anchor_coord}
        combat.begin_turn(b, grid)
        self.assertNotIn('Burning', b.timedEffects)

    def test_prepared_trials_and_interactive_turn_match(self):
        party = createPartyList(['Adrel'], str(DATA) + '/')
        enemies = createMonsterList(['Vampire Umbral Lord'], DATA)
        grid = Map(20, party, enemies)
        grid.environment.update(light='Sunlight', lair=True, flight=False)
        grid.terrain['Running water'] = {enemies[0]._anchor_coord}
        manual = deepcopy(grid)
        m = manual.enemy[0]
        combat.begin_turn(m, manual)
        manual.graphicsViewer = Mock()
        combat.takeTurn(m, manual, True)
        rules.end_turn(m, manual)
        trials = []
        def observe(actor, board):
            if actor in board.enemy:
                trials.append(actor)
        with patch.object(encounterSim, 'takeTurn', observe):
            encounterSim.Encounter(party, [], enemies, 2, max_rounds=1, prepared_map=grid)
        self.assertEqual(len(trials), 2)
        for actor in trials:
            self.assertEqual((actor.health, actor.legRes, actor.speed), (m.health, m.legRes, m.speed))
        self.assertEqual(m.health, m.maxHealth - 40)
        self.assertEqual(enemies[0].health, enemies[0].maxHealth)
