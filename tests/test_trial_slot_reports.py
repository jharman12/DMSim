"""Spell-slot reports are per-trial deltas from the state being simulated."""
import os
import random
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from model.Simulation import encounterSim as sim
from model.map import Map
from model.monster import createMonsterList
from model.player import createPartyList


class SlotReports(unittest.TestCase):
    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        path = str(ROOT / 'actors' / 'savedObjs') + os.sep
        self.party = createPartyList(['Cobo'], path)
        self.enemy = createMonsterList(['Goblin'], path)
        self.grid = Map(20, self.party, self.enemy)
        self.party[0].spellSlots.update({'1': 1, '2': 0})
        self.enterContext(patch.object(sim.Encounter, 'printEncounterStats'))

    def test_prepared_spend_and_recovery_are_relative_to_start_each_trial(self):
        def cast(actor, grid, **kwargs):
            if actor.is_player:
                actor.spellSlots['1'] -= 1
                actor.spellSlots['2'] += 1

        with patch.object(sim, 'takeTurn', cast):
            result = sim.Encounter(self.party, [], self.enemy, 3, prepared_map=self.grid, max_rounds=1)
        self.assertEqual(len(result.combatStats), 3)
        for trial in result.combatStats:
            record, = trial['party_stats']
            self.assertEqual(record['spell_slots_start'], self.party[0].spellSlots)
            self.assertEqual(record['spell_slots_used']['1'], 1)
            self.assertEqual(record['spell_slots_used']['2'], -1)
            self.assertEqual(record['spell_slots_remaining']['1'], 0)
            self.assertEqual(record['spell_slots_remaining']['2'], 1)
        self.assertEqual(self.party[0].spellSlots['1'], 1)
        self.assertEqual(self.party[0].spellSlots['2'], 0)

    def test_fresh_and_prepared_no_spending(self):
        for prepared in (None, self.grid):
            with self.subTest(prepared=prepared is not None), patch.object(sim, 'takeTurn'):
                result = sim.Encounter(self.party, [], self.enemy, 1, prepared_map=prepared, max_rounds=1)
                record, = result.combatStats[0]['party_stats']
                expected = self.party[0].maxSpellSlots if prepared is None else self.party[0].spellSlots
                self.assertEqual(record['spell_slots_start'], expected)
                self.assertFalse(any(record['spell_slots_used'].values()))
