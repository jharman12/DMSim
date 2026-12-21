"""Encounter mechanics shared by manual control and trials, with fixed rolls."""
import pickle
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from engine import battlefield, combat, dice, lifecycle, rules, special, tactics
from model.Interactive.interactiveEncounter import interactiveEncounter
from model.monster import createMonsterList
if __package__:
    from .test_combat_rules import DATA, arena
else:
    from test_combat_rules import DATA, arena


class EncounterRules(unittest.TestCase):
    def setUp(self):
        dice.set_roll_provider(lambda n, sides, *args: [1] * n)
        self.addCleanup(dice.clear_roll_provider)

    def test_shield_spill_and_attack_options(self):
        boss, foe, grid = arena('Lady Deathwhisper')
        self.assertEqual(boss.shieldHP, 150)
        self.assertTrue(rules.available(boss, 'Shadow Bolt'))
        self.assertFalse(rules.available(boss, 'Frostbolt'))
        with patch('engine.combat.concentration_save') as save:
            combat.takeDmg(foe, boss, 145, grid)
            save.assert_not_called()
            self.assertEqual(boss.shieldHP, 5)
            combat.takeDmg(foe, boss, 20, grid)
            save.assert_called_once_with(boss, 15, grid)
        self.assertEqual(boss.health, boss.maxHealth - 15)
        self.assertFalse(rules.available(boss, 'Shadow Bolt'))
        self.assertTrue(rules.available(boss, 'Frostbolt'))
        rules.reset_resources(boss)
        self.assertEqual(boss.shieldHP, 150)

    def test_phase_preserves_slot_and_turn_budget(self):
        boss, foe, grid = arena('Professor Putricide, Phase 1')
        order = {boss: 15, foe: 10}
        pos = boss._anchor_coord
        boss.legRes = 0
        boss.hasAction = False
        combat.takeDmg(foe, boss, 999, grid)
        self.assertTrue(boss.alive)
        self.assertEqual((boss.health, boss.legRes), (299, 4))
        self.assertFalse(boss.hasAction)
        self.assertEqual(boss.multiAttack['Thrash'], 4)
        self.assertIn('Choking Gas Bombs', boss.specialActions)
        self.assertNotIn('Spawn Volatile Ooze', boss.specialActions)
        self.assertIs(grid.arrayCenters[pos], boss)
        self.assertFalse(combat.removeDeadActors(grid, order))
        self.assertEqual(list(order), [boss, foe])
        combat.takeDmg(foe, boss, 299, grid)
        self.assertEqual(combat.removeDeadActors(grid, order), [boss])

    def test_regeneration_and_damage_type(self):
        for name in ('Troll', 'Death Slaad'):
            a, b, grid = arena(name)
            a.health -= 20
            combat.begin_turn(a, grid)
            self.assertEqual(a.health, a.maxHealth - 10)
        a, b, grid = arena('Troll')
        combat.takeDmg(b, a, 5, grid, 'Fire')
        combat.begin_turn(a, grid)
        self.assertEqual(a.health, a.maxHealth - 5)
        combat.takeDmg(b, a, 100, grid)
        self.assertTrue(combat.begin_turn(a, grid))
        self.assertEqual(a.health, 10)
        combat.takeDmg(b, a, 10, grid, 'Acid')
        self.assertFalse(a.alive)

    def test_auras_and_death_bursts(self):
        a, b, grid = arena('Frost Wyrm')
        b.health -= 30
        special.heal(b, 10, grid)
        combat.takeHealing(b, b, 10, grid)
        self.assertEqual(b.health, 970)
        a.alive = False
        special.heal(b, 10, grid)
        self.assertEqual(b.health, 980)

        a, b, grid = arena('Questing Knight')
        rules.apply_condition(a, 'Frightened', grid, b)
        self.assertFalse(a.timedEffects)
        a, b, grid = arena('Abomination')
        combat.begin_turn(b, grid)
        self.assertEqual(b.health, 996)
        for name, damage in [('The Damned', 5), ('Ice Mephit', 1)]:
            a, b, grid = arena(name)
            combat.takeDmg(b, a, 999, grid)
            lifecycle.die(a, grid)
            self.assertEqual(b.health, 1000 - damage)

    def test_bomb_manual_and_automatic_match(self):
        a, b, grid = arena('Prince Valanar')
        b.damageResistances.update(('Necrotic', 'Slashing'))
        manual = deepcopy(grid)
        manual.graphicsViewer = Mock()
        m = manual.enemy[0]
        combat.begin_turn(a, grid)
        combat.begin_turn(m, manual)
        combat.takeTurn(a, grid)
        _, _, choices, best = combat.takeTurn(m, manual, True)
        self.assertEqual(best.name, 'Kinetic Bomb')
        self.assertTrue(combat.doAction(m, manual, best))
        for board, boss in [(grid, a), (manual, m)]:
            bomb, = battlefield.objects(board)
            self.assertEqual(bomb.altitude, 20)
            tactics.attack(board.party[0], bomb, board, 20, False)
            self.assertEqual(bomb.altitude, 25)
            combat.takeDmg(boss, bomb, 300, board)
            self.assertTrue(bomb.alive)
            combat.begin_turn(boss, board)
            combat.begin_turn(boss, board)
            self.assertEqual(bomb.altitude, 5)
            combat.begin_turn(boss, board)
            self.assertFalse(bomb.alive)
            self.assertIn('Prone', board.party[0].timedEffects)

    def test_objects_are_targetable_and_release_on_destruction(self):
        for name in ('Giant Spider', 'Nerubian Crypt Fiend', 'Lord Marrowgar'):
            a, b, grid = arena(name)
            if name == 'Giant Spider':
                special.weapon_hit(a, b, a.weaponList[-1], grid, False)
            else:
                special.resolve(a, grid, next(iter(a.specialActions)), b._anchor_coord)
            obj, = battlefield.objects(grid)
            order = {a: 1, b: 0}
            combat.removeDeadActors(grid, order)
            self.assertNotIn(obj, order)
            self.assertEqual(rules.movement(b), 0)
            combat.takeDmg(b, obj, 100, grid, 'Fire')
            self.assertGreater(rules.movement(b), 0)
            combat.removeDeadActors(grid, order)
            self.assertNotIn(obj, grid.arrayCenters.values())

    def test_ooze_locks_and_zone_once_per_turn_across_save(self):
        a, b, grid = arena('Professor Putricide, Phase 1')
        combat.begin_turn(a, grid)
        for name in ['Spawn Volatile Ooze', 'Spawn Gas Cloud']:
            coord = special.suggest(a, grid, a.specialActions[name])[1]
            self.assertTrue(special.resolve(a, grid, name, coord))
            self.assertFalse(rules.available(a, name))
        ooze, cloud = battlefield.objects(grid)
        self.assertEqual(rules.movement(b), 0)
        combat.takeDmg(b, ooze, 100, grid)
        self.assertGreater(rules.movement(b), 0)
        self.assertTrue(rules.available(a, 'Spawn Gas Cloud'))
        self.assertFalse(rules.available(a, 'Spawn Volatile Ooze'))
        combat.takeDmg(b, cloud, 100, grid, 'Fire')
        self.assertTrue(rules.available(a, 'Spawn Volatile Ooze'))
        for _ in range(2):
            special.resolve(a, grid, 'Mutated Slime', b._anchor_coord)
        combat.begin_turn(b, grid)
        battlefield.touch(b, grid)
        self.assertEqual(b.health, 992)
        restored = pickle.loads(pickle.dumps(grid))
        battlefield.touch(restored.party[0], restored)
        self.assertEqual(restored.party[0].health, 992)
        combat.begin_turn(a, grid)
        self.assertEqual(grid.hazards[0]['radius'], 10)
        combat.begin_turn(b, grid)
        self.assertEqual(b.health, 984)

    def test_summon_order_and_cleanup_in_both_modes(self):
        for manual in (True, False):
            a, b, grid = arena('Sneed’s Shredder')
            order = {a: 14, b: 10}
            if manual:
                enc = interactiveEncounter([b], [], [a], 20, None)
                enc.sortedInitList, enc.map, enc.curTurn = order, grid, 0
                enc.graphicsViewer = Mock(character_objs=[])
                grid.combatLog = Mock()
            combat.takeDmg(b, a, 999, grid)
            if manual:
                enc.removeDeadActors()
            else:
                combat.removeDeadActors(grid, order)
            pilot, = grid.enemy
            self.assertEqual(list(order), [pilot, b])
            self.assertTrue(pilot.name.startswith('Sneed'))
            self.assertIs(grid.arrayCenters[pilot._anchor_coord], pilot)
            if manual:
                self.assertEqual(enc.curTurn, 0)
                self.assertIn(pilot, enc.totalList)

    def test_undead_fortitude_exceptions(self):
        dice.set_roll_provider(lambda n, sides, *args: [20] * n)
        for name in ('Zombie', 'Nerubian Crypt Fiend'):
            for kind, critical, survives in [('Fire', False, True), ('Radiant', False, False),
                                             ('Fire', True, False)]:
                actor, foe, grid = arena(name)
                actor.health = 1
                combat.takeDmg(foe, actor, 3, grid, kind, critical=critical)
                self.assertEqual(bool(actor.alive), survives)
                if survives:
                    self.assertEqual(actor.health, 1)

    def test_bloodied_tomb_and_echo(self):
        a, b, grid = arena('Sindragosa')
        self.assertFalse(special.resolve(a, grid, 'Ice Tombs', b._anchor_coord))
        a.health = a.maxHealth // 2
        self.assertTrue(special.resolve(a, grid, 'Ice Tombs', b._anchor_coord))
        tomb, = battlefield.objects(grid)
        self.assertTrue(battlefield.covered(b))
        hp = b.health
        combat.takeDmg(a, b, 100, grid)
        self.assertEqual(hp, b.health)
        self.assertFalse(combat.begin_turn(b, grid))
        self.assertEqual(b.health, hp - 7)
        combat.takeDmg(a, tomb, 100, grid, 'Fire')
        self.assertFalse(battlefield.covered(b))
        self.assertFalse(rules.incapacitated(b))
        self.assertEqual(rules.movement(b), b.speed)

        a, b, grid = arena('Val’kyr Herald')
        special.resolve(a, grid, 'Severed Essence', b._anchor_coord)
        echo, = battlefield.objects(grid)
        self.assertEqual(echo.health, 4)
        self.assertEqual(echo.ac, b.ac)
        combat.begin_turn(a, grid)
        self.assertEqual(b.health, 992)
        combat.takeDmg(b, echo, 4, grid)
        combat.begin_turn(a, grid)
        self.assertEqual(b.health, 992)

    def test_summon_inserted_after_passed_slot_waits_and_merge_updates_map(self):
        a, b, grid = arena('Rotface')
        order = {a: 15, b: 10}
        grid.currentActor = b
        grid.pendingTurns = []
        self.assertTrue(battlefield.summon(a, grid, 'Plagueworks Ooze', b))
        combat.removeDeadActors(grid, order)
        self.assertFalse(grid.pendingTurns)
        ooze = grid.enemy[-1]
        grid.currentActor = a
        grid.pendingTurns = [b]
        self.assertTrue(battlefield.summon(a, grid, 'Plagueworks Ooze', ooze, 5))
        combat.removeDeadActors(grid, order)
        second = grid.enemy[-1]
        self.assertEqual(grid.pendingTurns, [second, b])
        hp = second.health + ooze.health
        self.assertTrue(battlefield.merge(ooze, grid))
        combat.removeDeadActors(grid, order)
        self.assertNotIn(ooze, order)
        self.assertEqual(second.health, hp)
        self.assertEqual(list(grid.arrayCenters.values()).count(second), 3)
        self.assertEqual(len(rules.sequence(second, second.weaponList[0])), 2)

    def test_invocation_and_marshal(self):
        a, b, grid = arena('Prince Valanar', 'Zombie')
        prince, knight = createMonsterList(['Prince Keleseth', 'Death Knight'], DATA)
        for actor in [prince, knight]:
            self.assertTrue(battlefield.place(a, grid, actor, a._anchor_coord, 10))
        combat.begin_turn(a, grid)
        self.assertTrue(a.invoked)
        self.assertEqual(a.legActions, 4)
        self.assertEqual(rules.adjusted(a, [(8, 'Force')])['Force'], 16)
        rules.end_turn(a, grid)
        self.assertTrue(prince.invoked)
        self.assertFalse(a.invoked)
        self.assertTrue(lifecycle.aura(a, grid, 'marshal'))
        rules.apply_condition(knight, 'Stunned', grid, b)
        self.assertFalse(lifecycle.aura(a, grid, 'marshal'))

    def test_legacy_create_specter_requires_fresh_remains(self):
        a, b, grid = arena('Wraith')
        ally, = createMonsterList(['Guard'], DATA)
        self.assertTrue(battlefield.place(b, grid, ally, b._anchor_coord, 5))
        order = {a: 15, b: 12}
        combat.removeDeadActors(grid, order)
        self.assertFalse(battlefield.raise_spirit(a, grid))
        combat.takeDmg(a, b, 1100, grid)
        combat.removeDeadActors(grid, order)
        grid.graphicsViewer = Mock()
        combat.begin_turn(a, grid)
        _, _, choices, _ = combat.takeTurn(a, grid, True)
        raise_action = next(c for c in choices if c.name == 'Create Specter')
        self.assertTrue(combat.doAction(a, grid, raise_action))
        combat.removeDeadActors(grid, order)
        self.assertEqual(list(order)[1].catalog_name, 'Specter')
        self.assertFalse(battlefield.raise_spirit(a, grid))

    def test_inhale_cycles_and_slime_removal(self):
        a, b, grid = arena('Festergut')
        spec = a.bonuses[0]
        for hp in (994, 991, 991):
            combat.begin_turn(b, grid)
            self.assertEqual(b.health, hp)
            rules.end_turn(b, grid)
            if a.inhales < 2:
                self.assertTrue(tactics.bonus(a, grid, spec))
        self.assertFalse(rules.available(a, spec['name']))
        self.assertTrue(special.resolve(a, grid, 'Pungent Blight', b._anchor_coord))
        self.assertEqual(a.inhales, 0)
        a, b, grid = arena('Rotface')
        self.assertTrue(special.resolve(a, grid, 'Slime Spray', b._anchor_coord))
        before = b.health
        combat.begin_turn(b, grid)
        self.assertEqual(b.health, before - 4)
        grid.graphicsViewer = Mock()
        choice = next(c for c in combat.takeTurn(b, grid, True)[2] if c.type == 'scrape')
        self.assertTrue(combat.doAction(b, grid, choice))
        self.assertNotIn('Slimed', b.timedEffects)

    def test_raised_zombie_and_mutated_infection(self):
        a, b, grid = arena('Plague-Dog')
        b.health = 1
        special.resolve(a, grid, 'Decimate', b._anchor_coord)
        self.assertEqual(len(grid.enemy), 1)
        combat.begin_turn(a, grid)
        self.assertEqual(grid.enemy[-1].catalog_name, 'Zombie')
        a, b, grid = arena('Rotface')
        special.resolve(a, grid, 'Mutated Infection', b._anchor_coord)
        dice.set_roll_provider(lambda n, sides, *args: [20] * n)
        rules.end_turn(b, grid)
        order = {a: 13, b: 8}
        combat.removeDeadActors(grid, order)
        self.assertEqual(list(order)[1].catalog_name, 'Plagueworks Ooze')
