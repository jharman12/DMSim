"""Fixed-roll checks for shared special actions, defenses and legacy actors."""
import os
import pickle
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from engine import combat, dice, rules, special
from engine.size_utils import get_actor_anchor_index
from model.map import Map
from model.monster import createMonsterList, monster_from_record
from model.player import createPartyList

DATA = Path(__file__).resolve().parents[1] / 'actors' / 'savedObjs'


def arena(name, victim='Goblin'):
    actor, target = createMonsterList([name, victim], DATA)
    actor.size = target.size = 25
    grid = Map(20, [target], [actor])
    for c in grid.arrayCenters:
        grid.arrayCenters[c] = ''
    center = len(grid._coord_list) // 2
    neighbor = grid.neighbors(grid._coord_list[center])[0]
    for obj, idx in [(actor, center), (target, neighbor)]:
        obj._anchor_coord = grid._coord_list[idx]
        grid.arrayCenters[obj._anchor_coord] = obj
    target.health = target.maxHealth = 1000
    target.ac = 1
    return actor, target, grid


class CombatRules(unittest.TestCase):
    def setUp(self):
        dice.set_roll_provider(lambda n, sides, *args: [1] * n)
        self.addCleanup(dice.clear_roll_provider)

    def test_save_bonus_magic_and_legendary(self):
        actor, = createMonsterList(['Death Knight'], DATA)
        actor.legRes = 1
        self.assertFalse(dice.rollSave(actor, 'Wisdom', 10))
        self.assertEqual(actor.legRes, 1)
        self.assertFalse(dice.rollSave(actor, 'Wisdom', 11))
        self.assertEqual(actor.legRes, 0)
        self.assertTrue(dice.rollSave(actor, 'Wisdom', 11))
        with patch('engine.dice.rollDice', return_value=[15]):
            self.assertFalse(dice.rollSave(actor, 'Wisdom', 20, magical=True))

    def test_player_save_and_legacy_fallback(self):
        hero, = createPartyList(['Galleus'], str(DATA) + os.sep)
        self.assertIn('Constitution', hero.saveProficiencies)
        mod = (hero.modDict['Constitution'] - 10) // 2
        self.assertFalse(dice.rollSave(hero, 'Constitution', 1 + mod + hero.proficiency))
        self.assertEqual(hero.weaponList[0].damageTypes, ['Piercing'])
        old = monster_from_record('Old', dict(ac=11, health=10, speed=30, size=25,
            modDict={'Dexterity': 10}, weaponList=[dict(name='Club', attackType='Melee',
            range=5, attackMod=2, diceCount=1, diceType=4, dmgMod=2)]))
        self.assertEqual(combat.monster_weapon_damage(old.weaponList[0], None), 3)
        self.assertFalse(old.specialActions)

    def test_resistances_by_component_and_concentration_once(self):
        a, b, grid = arena('Anduin Wrynn')
        b.damageImmunities = {'Fire'}
        b.damageVulnerabilities = {'Radiant'}
        b.damageResistances = {'Force'}
        with patch('engine.combat.concentration_save') as save:
            special.weapon_hit(a, b, a.weaponList[1], grid, True)
            save.assert_called_once_with(b, 12, grid)
        self.assertEqual(b.health, 988)
        self.assertEqual(rules.adjusted(b, [(3, 'Force'), (3, 'Force')])['Force'], 3)
        combat.takeDmg(a, b, 10, grid, 'Fire')
        self.assertEqual(b.health, 988)

    def test_sequences_and_immune_rider(self):
        for name, hits in [('Abomination', ['Cleaver', 'Cleaver', 'Crush']),
                           ('Brown Bear', ['Bite', 'Claws']),
                           ('Lord Marrowgar', ['Axe of the Frozen Throne', 'Bone Slice', 'Bone Slice'])]:
            a, b, grid = arena(name)
            b.conditionImmunities = {'Restrained', 'Prone'}
            with patch.object(special, 'weapon_hit', wraps=special.weapon_hit) as hit:
                combat.weaponAttack(a, [b], a.weaponList[0], grid)
                self.assertEqual([call.args[2].name for call in hit.call_args_list], hits)
                self.assertEqual(b.timedEffects, {})

    def test_recharge_shared_pool_restore_and_actor_isolation(self):
        a, b, grid = arena('Adult Silver Dragon')
        other = deepcopy(a)
        self.assertTrue(special.resolve(a, grid, 'Cold Breath', b._anchor_coord))
        self.assertFalse(rules.available(a, 'Paralyzing Breath'))
        self.assertTrue(rules.available(other, 'Paralyzing Breath'))
        restored = pickle.loads(pickle.dumps(a))
        for roll, ready in [(4, False), (5, True)]:
            with patch('engine.rules.rollDice', return_value=[roll]):
                combat.begin_turn(restored, grid)
            self.assertEqual(rules.available(restored, 'Paralyzing Breath'), ready)
        self.assertFalse(rules.available(a, 'Cold Breath'))
        a.defineSpellSlots()
        self.assertTrue(rules.available(a, 'Cold Breath'))

    def test_limited_uses_invalid_target_and_large_footprint(self):
        a, b, grid = arena('Spy Master')
        self.assertFalse(special.resolve(a, grid, 'Smoke Bomb', None))
        grid.arrayCenters[next(c for c in grid.arrayCenters if not grid.arrayCenters[c]
                               and grid.distanceCalc(grid._coord_idx[c], get_actor_anchor_index(b, grid)) == 1)] = b
        self.assertTrue(special.resolve(a, grid, 'Smoke Bomb', b._anchor_coord))
        self.assertFalse(special.resolve(a, grid, 'Smoke Bomb', b._anchor_coord))
        self.assertEqual(b.health, 992)
        self.assertIn('Blinded', b.timedEffects)
        combat.begin_turn(b, grid)
        combat.begin_turn(b, grid)
        self.assertNotIn('Blinded', b.timedEffects)

    def test_recharge_weapon_miss_and_delayed_hit(self):
        a, b, grid = arena('Deathspeaker High Priest')
        w = a.weaponList[1]
        combat.weaponAttack(a, [b], w, grid)
        self.assertEqual(b.health, 994)
        combat.weaponAttack(a, [b], w, grid)
        self.assertEqual(b.health, 994)
        combat.begin_turn(a, grid)
        self.assertEqual(b.health, 992)
        a.defineSpellSlots()
        b.ac = 99
        combat.weaponAttack(a, [b], w, grid)
        self.assertFalse(rules.available(a, w.name))
        self.assertFalse(a.delayedHits)

    def test_full_ai_and_manual_resolution_match(self):
        a, b, grid = arena('Hell Hound')
        copy = deepcopy(grid)
        copy.graphicsViewer = Mock()
        combat.begin_turn(a, grid)
        combat.takeTurn(a, grid)
        manual = copy.enemy[0]
        combat.begin_turn(manual, copy)
        _, _, choices, best = combat.takeTurn(manual, copy, interactive=True)
        self.assertEqual(best.name, 'Fire Breath')
        combat.doAction(manual, copy, best)
        self.assertEqual(b.health, 994)
        self.assertEqual(copy.party[0].health, b.health)
        self.assertEqual(manual.cooldowns, a.cooldowns)
        self.assertNotIn('Fire Breath', [x.name for x in combat.takeTurn(manual, copy, True)[2]])

    def test_area_success_and_failure_keep_types_separate(self):
        a, b, grid = arena('Death Knight')
        b.damageImmunities = {'Fire'}
        b.damageResistances = {'Necrotic'}
        with patch('engine.special.rollSave', return_value=False):
            self.assertTrue(special.resolve(a, grid, 'Hellfire Orb', b._anchor_coord))
        self.assertEqual(b.health, 998)
        a.defineSpellSlots()
        self.assertTrue(special.resolve(a, grid, 'Hellfire Orb', b._anchor_coord))
        self.assertEqual(b.health, 993)

    def test_hp_drain_does_not_leak_into_next_encounter(self):
        a, b, grid = arena('Vampire Nightbringer')
        a.health -= 20
        special.weapon_hit(a, b, a.weaponList[0], grid, False)
        self.assertEqual(b.maxHealth, 997)
        self.assertEqual(a.health, a.maxHealth - 17)
        rules.reset_resources(b)
        self.assertEqual(b.maxHealth, 1000)

    def test_physical_defense_and_exception(self):
        a, b, grid = arena('Goblin', 'Werewolf')
        blade = a.weaponList[0]
        for material, amount in [('', 0), ('Adamantine', 0), ('Silvered', 3), ('Magical', 3)]:
            blade.material = material
            before = b.health
            special.weapon_hit(a, b, blade, grid, False)
            self.assertEqual(before - b.health, amount)

    def test_mixed_spell_damage_uses_individual_defenses(self):
        a, b, grid = arena('Archpriest')
        b.damageImmunities = {'Fire'}
        b.damageVulnerabilities = {'Radiant'}
        choice = combat.myAction('Flame Strike', 'Sdmg', 1, 1, a._anchor_coord,
                                  a._anchor_coord, [b._anchor_coord])
        combat.doAction(a, grid, choice)
        self.assertEqual(b.health, 992)

    def test_nonstacking_wounds_end_on_heal(self):
        a, b, grid = arena('Edwin VanCleef')
        combat.weaponAttack(a, [b], a.weaponList[0], grid)
        self.assertEqual(len(b.wounds), 1)
        before = b.health
        combat.begin_turn(b, grid)
        self.assertEqual(b.health, before - 2)
        combat.takeHealing(a, b, 1, grid)
        self.assertFalse(b.wounds)

    def test_repeated_special_and_follow_up(self):
        a, b, grid = arena('Sister Svalna')
        self.assertTrue(special.resolve(a, grid, 'Divine Surge', b._anchor_coord))
        self.assertEqual(b.health, 986)
        a, b, grid = arena('Pustulating Horror')
        self.assertTrue(special.resolve(a, grid, 'Spit Plague', b._anchor_coord))
        self.assertEqual(b.health, 985)
        self.assertIn('Poisoned', b.timedEffects)

    def test_every_special_action_has_legal_targets_and_resolves(self):
        import json
        records = json.loads((DATA / 'monsters.json').read_bytes())
        for name, record in records.items():
            for spec in record.get('specialActions', []):
                with self.subTest(name=name, attack=spec['name']):
                    a, b, grid = arena(name)
                    self.assertTrue(special.resolve(a, grid, spec['name'], b._anchor_coord))
                    if spec.get('uses') == 1 or spec.get('recharge'):
                        self.assertFalse(rules.available(a, spec['name']))

    def test_invalid_resource_metadata_is_rejected(self):
        a, _, _ = arena('Spy Master')
        with self.assertRaises(ValueError):
            rules.configure(a, {'specialActions': [dict(a.specialActions['Smoke Bomb'], uses=0)]})
