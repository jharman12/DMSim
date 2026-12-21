from copy import deepcopy
import random as r
import numpy as np
#import matplotlib.pyplot as plt
import time
#import pandas as pd
import sys
import pathlib

# Add root directory to path for imports
dmSimPath = str(pathlib.Path(__file__).parent.parent.parent.resolve())
if getattr(sys, 'frozen', False):
    import app_paths as _ap
    dmSimPath = str(_ap.APP_ROOT)
sys.path.insert(0, dmSimPath)

from engine import companions
from engine.martial import initiative
from engine.combat import takeTurn, removeDeadActors, reset_actor, begin_turn, finish_turn
from engine.persistent import tick_persistent_spells
from engine.dice import rollSave
from model.map import Map

class SimulationCancelled(Exception):
    """The caller requested that the current batch stop."""


class Encounter:
    def __init__(self, partyList, npcList, enemyList, n, progress_callback=None,
                 *, cancelled=None, max_rounds=200, prepared_map=None):
        if n < 1 or max_rounds < 1:
            raise ValueError("Trial count and round limit must be positive.")
        self.winners = []
        self.partyState = []
        self.combatStats = []
        self.coverage = {}
        for a in (prepared_map.party if prepared_map is not None else partyList + npcList):
            notes = list(getattr(a,'coverage_notes',[]))
            manual = sorted(getattr(a,'manual_spells',()))
            if manual:
                notes.append('Manual or partial spells: '+', '.join(manual))
            if notes:
                self.coverage[a.name] = ' '.join(notes)
        self._cancelled = cancelled
        self.max_rounds = max_rounds
        self.prepared = prepared_map is not None
        for i in range(n):
            self._check_cancel()
            # Never recycle dead actors or depleted resources between trials.
            if prepared_map is None:
                self.preCombat(*deepcopy((partyList, npcList, enemyList)))
            else:
                grid = deepcopy(prepared_map)
                self.preCombat(grid.party, [], grid.enemy, grid)
            if progress_callback is not None:
                progress_callback(i + 1, n)
        self._cancelled = None
        self.printEncounterStats(partyList, npcList)

    def _check_cancel(self):
        if self._cancelled and self._cancelled():
            raise SimulationCancelled()

    def preCombat(self, partyList, npcList, enemyList, grid=None):
        enemy2List = list(enemyList) if grid is None else grid.enemy
        party2List = partyList + npcList if grid is None else grid.party
        # Keep all actors for statistics even as the map removes casualties.
        partyList, npcList = list(partyList), list(npcList)
        if grid is None:
            companions.attach(party2List)
            companions.attach(enemy2List)
        totalList = enemy2List+party2List
        for number, actor in enumerate(totalList):
            if grid is None:
                reset_actor(actor)
            if not hasattr(actor, "actor_id"):
                actor.actor_id = number

        # Prepared encounters can start with depleted slots. Capture the actual
        # pool on this detached copy before any casts or sorcery conversions.
        starting_slots = {a: dict(getattr(a, "spellSlots", {})) for a in partyList + npcList}

        # Run combat and get results
        survivors, turns, winner = self.combat2(enemyList=enemy2List, partyList=party2List, grid=grid)
        self.winners.append((survivors, turns, winner))
        
        # Track detailed stats for each party member
        combatStat = {
            'winner': winner,
            'turns': turns,
            'party_stats': [],
            'any_deaths': False
        }
        
        partyList = [a for a in partyList if not getattr(a, "owner", None)]
        npcList = [a for a in npcList if not getattr(a, "owner", None)]
        for actor in partyList + npcList:
            is_alive = actor in party2List and actor.health > 0
            # Net spend can be negative when a caster creates extra slots.
            spell_slots_used = {
                level: count - actor.spellSlots.get(level, 0)
                for level, count in starting_slots[actor].items()
            }
            
            combatStat['party_stats'].append({
                'name': actor.name,
                'final_health': max(0, actor.health),
                'max_health': actor.maxHealth,
                'health_percent': (max(0, actor.health) / actor.maxHealth * 100) if actor.maxHealth > 0 else 0,
                'is_alive': is_alive,
                'spell_slots_start': starting_slots[actor],
                'spell_slots_used': spell_slots_used,
                'spell_slots_remaining': dict(getattr(actor, "spellSlots", {}))
            })
            
            if not is_alive:
                combatStat['any_deaths'] = True
        
        self.combatStats.append(combatStat)
        
        # Keep legacy tracking for compatibility
        stateHealth = [[x.name, x.health, x.maxHealth, getattr(x, "spellSlots", {})] for x in partyList] + [[x.name, x.health, x.maxHealth, getattr(x, "spellSlots", {})] for x in npcList]
        for state in stateHealth:
            if state[1] < 0:
                state[1] = 0
        ##print(stateHealth)
        self.partyState.append(stateHealth)

    def combat2(self, enemyList, partyList, grid=None):
        map = grid if grid is not None else Map(20, partyList, enemyList)
        totalList = enemyList + partyList
        from engine.hero_classes import ready
        if grid is None:
            for actor in totalList:
                ready(actor,map)
        initList = {x:(r.randint(1,20) + initiative(x)) for x in totalList}
        from engine import steeds
        steeds.initiative(initList, map, position=grid is None)
        sortedInitList = dict(sorted(initList.items(), key = lambda x:x[1], reverse=True))
        turn = 0
        while len(map.party) != 0 and len(map.enemy) != 0:
            self._check_cancel()
            if turn >= self.max_rounds:
                return [a.name for a in sortedInitList], turn, "Inconclusive"
            turn += 1
            for actor in list(sortedInitList):
                self._check_cancel()
                if not map.enemy or not map.party:
                    break
                if actor not in sortedInitList or not actor.alive:
                    continue
                can_act = begin_turn(actor, map)
                removeDeadActors(map, sortedInitList)
                if can_act and map.enemy and map.party:
                    takeTurn(actor, map, interactive=False)
                    removeDeadActors(map, sortedInitList)
                if actor in map.party and not getattr(actor, "owner", None):
                    for enemy in list(map.enemy):
                        if enemy.legActions and map.party:
                            enemy.takeLegAction(map)
                            removeDeadActors(map, sortedInitList)
                finish_turn(actor, map)
                # Commanded summons can inflict lethal damage after the owner's action.
                if getattr(actor, "undead_spirit", None) or getattr(actor, "steed", None):
                    removeDeadActors(map, sortedInitList)
            tick_persistent_spells(map)

        survivors = [x.name for x in list(sortedInitList.keys()) if x.health > 0]
        #print(survivors)
        if len(enemyList) == 0:
            winner = 'Party'
        else:
            winner = 'Enemy'
        #print('Winner: ' + winner+ '. Turns: '+ str(turn) + '. Survivors: ' + str(survivors) + '\n')
        return survivors, turn, winner
    
    def printEncounterStats(self, partyList, npcList):
        """Print detailed statistics about the simulated encounters."""
        if not self.combatStats:
            return
        
        n_sims = len(self.combatStats)
        party_wins = sum(1 for stat in self.combatStats if stat['winner'] == 'Party')
        enemy_wins = sum(1 for stat in self.combatStats if stat['winner'] == 'Enemy')
        
        print("\n" + "="*60)
        print("ENCOUNTER ANALYSIS")
        print("="*60)
        
        # Win rate
        print(f"\nWin Rate:")
        print(f"  Party Wins: {party_wins}/{n_sims} ({party_wins/n_sims*100:.1f}%)")
        print(f"  Enemy Wins: {enemy_wins}/{n_sims} ({enemy_wins/n_sims*100:.1f}%)")
        
        # Combat length
        avg_turns = sum(stat['turns'] for stat in self.combatStats) / n_sims
        min_turns = min(stat['turns'] for stat in self.combatStats)
        max_turns = max(stat['turns'] for stat in self.combatStats)
        print(f"\nCombat Duration:")
        print(f"  Average Rounds: {avg_turns:.1f}")
        print(f"  Min Rounds: {min_turns}")
        print(f"  Max Rounds: {max_turns}")
        
        # Death statistics
        combats_with_deaths = sum(1 for stat in self.combatStats if stat['any_deaths'])
        print(f"\nParty Deaths:")
        print(f"  Combats with deaths: {combats_with_deaths}/{n_sims} ({combats_with_deaths/n_sims*100:.1f}%)")
        
        # Per-character statistics
        all_characters = partyList + npcList
        print(f"\nPer-Character Statistics:")
        
        for character in all_characters:
            char_stats = []
            for combat in self.combatStats:
                char_stat = next((s for s in combat['party_stats'] if s['name'] == character.name), None)
                if char_stat:
                    char_stats.append(char_stat)
            
            if not char_stats:
                continue
            
            deaths = sum(1 for s in char_stats if not s['is_alive'])
            avg_health_percent = sum(s['health_percent'] for s in char_stats) / len(char_stats)
            avg_final_health = sum(s['final_health'] for s in char_stats) / len(char_stats)
            
            print(f"\n  {character.name}:")
            print(f"    Death Rate: {deaths}/{n_sims} ({deaths/n_sims*100:.1f}%)")
            print(f"    Avg Final Health: {avg_final_health:.1f}/{character.maxHealth} ({avg_health_percent:.1f}%)")
            
            # Spell slot usage
            if getattr(character, "maxSpellSlots", None):
                print("    Avg Net Spell Slots Used:")
                for level in sorted(character.maxSpellSlots.keys()):
                    if level == '0' or character.maxSpellSlots[level] == 0:
                        continue
                    total_used = sum(s['spell_slots_used'].get(level, 0) for s in char_stats)
                    avg_used = total_used / len(char_stats)
                    max_slots = char_stats[0]['spell_slots_start'].get(level, 0)
                    print(f"      Level {level}: {avg_used:.1f}/{max_slots}")
        
        print("\n" + "="*60)
    
    def combat(self, enemyList, partyList):
        """Keep the legacy entry point on the shared initiative and death-save rules."""
        return self.combat2(enemyList, partyList)

    def runStats(self, sims):
        # Optional source-only plotting dependencies are excluded from the desktop build.
        import matplotlib.pyplot as plt
        import pandas as pd

        unpackedState = []
        for state in self.partyState:
            for player in state:
                unpackedState.append([player[0], player[1], player[2]])


        dmgLines = []
        ccList = []
        with open('encounter.out') as infile:
            for line in infile:
                if 'dmg' in line: # who did and took the most dmg
                    split = line.split()
                    if split[3] =='0':
                        continue
                    dmgLines.append([split[0], split[3], split[6]])
                if 'Failed' in line:
                    split = line.split()
                    ccList.append(split[0])

        df = pd.DataFrame({
            'Attacker': [x[0] for x in dmgLines],
            'Damage': [float(x[1]) for x in dmgLines],
            'Victim': [x[2] for x in dmgLines]
        })
        df2 = pd.DataFrame({
            'Name': ccList
        })

        df3 = pd.DataFrame({
            'name': [x[0] for x in unpackedState],
            'curHealth': [x[1] for x in unpackedState ],
            'maxHealth': [x[2] for x in unpackedState ]
        })


        howMuchDmg = df.groupby('Attacker')['Damage'].apply(np.sum).div(sims)
        victimDmg = df.groupby('Victim')['Damage'].apply(np.sum).div(sims)

        Failures = df2['Name'].value_counts().div(sims)
        df3['Percent'] = 100 * df3['curHealth']/df3['maxHealth']
        Percent = df3.groupby('name')['Percent'].apply(np.mean)
        max = sum(df3['maxHealth'])
        curr = sum(df3['curHealth'])
        #print(curr/max)
        ##print(Failures)
        ##print(howMuchDmg)
        ##print(victimDmg)


        self.dmgTaken_plt = victimDmg.plot.barh(y = 'Damage Taken', title = 'Average Damage Taken in Combat')
        #plt.show()
        self.dmgDone_plt = howMuchDmg.plot.barh(y = 'Damage Done', title = 'Average Damage Done in Combat')
        plt.show()
        self.healthRemaining_plt = Percent.plot.barh(y = 'Percent Health Left', title = 'Average Percent of Health after combat')
        plt.show()

        
