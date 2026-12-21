from collections import Counter
import random as r
import numpy as np
import time
import numpy as np
import time
import sys
import pathlib
from PyQt5.QtCore import QThread, pyqtSignal

# Add root directory to path for imports
dmSimPath = str(pathlib.Path(__file__).parent.parent.parent.resolve())
if getattr(sys, 'frozen', False):
    import app_paths as _ap
    dmSimPath = str(_ap.APP_ROOT)
sys.path.insert(0, dmSimPath)
from engine.combat import begin_turn, legendary_responders, takeTurn, removeDeadActors
from engine.rules import end_turn, reset_resources
from engine.persistent import tick_persistent_spells
from engine.utils import dprint
from model.map import Map


class interactiveEncounter:

    def __init__(self, partyList, npcList, enemyList, numHexes, mapImage):
        self.numHexes = numHexes
        self.mapImage = mapImage
        self.enemy2List = [enemy for enemy in enemyList]
        self.party2List = [party for party in partyList] + [npc for npc in npcList]
        self.totalList = self.enemy2List+self.party2List
        self._assign_actor_ids()
        for actor in self.totalList:
            actor.health = actor.maxHealth
            actor.defineSpellSlots()
            reset_resources(actor)
            actor.legRes = actor.maxLegRes
            actor.legActions = actor.maxLegActions
            actor.cc = []
            actor.restrained = []
            actor.concentration_spell = None  # no active concentration on encounter start
            actor.active_conditions = set()   # display-only condition tracking
            # Ensure every actor has maxSpeed so end_turn can restore it correctly.
            if not hasattr(actor, 'maxSpeed'):
                actor.maxSpeed = actor.speed
            actor.hasAction = True
            actor.hasBonusAction = True
            # Reset damage dealt counter for player actors.
            if getattr(actor, 'is_player', False):
                actor._damage_dealt = 0
            # Snapshot monster spell use counts so the GUI can show max checkboxes correctly.
            if not getattr(actor, 'is_player', False):
                actor._spell_max_uses = {
                    name: entry[0]
                    for name, entry in getattr(actor, 'spells', {}).items()
                    if isinstance(entry, list) and len(entry) >= 2
                }

    
    def _assign_actor_ids(self):
        """Number combatants once, independently of initiative and later deaths."""
        names = [getattr(a, 'catalog_name', a.name) for a in self.totalList]
        counts = Counter(names)
        used = set(names)
        sequence = Counter()
        interactive = getattr(self, 'interactive_actors', None)
        selected = set()
        for number, (actor, name) in enumerate(zip(self.totalList, names)):
            was_selected = interactive is not None and actor.name in interactive
            actor.actor_id = number
            actor.catalog_name = name
            actor.name = name
            # Existing log, manual dice and action APIs use actor names as keys.
            # Reserve literal names too, e.g. a homebrew monster called "Goblin 1".
            if counts[name] > 1:
                while actor.name in used:
                    sequence[name] += 1
                    actor.name = f'{name} {sequence[name]}'
                used.add(actor.name)
            if was_selected:
                selected.add(actor.name)
        if interactive is not None:
            self.interactive_actors = selected

    def __setstate__(self, state):
        self.__dict__.update(state)
        if any(not hasattr(a, 'actor_id') for a in self.totalList):
            self._assign_actor_ids()
            if getattr(self, 'sortedInitList', None):
                self.curTurn = min(self.curTurn, len(self.sortedInitList) - 1)

    def __getstate__(self):
        state = self.__dict__.copy()
        state.pop("qtStuff", None)
        return state

    def preCombat(self, graphicsViewer):
        partyList = self.party2List
        enemyList = self.enemy2List
        self.map = Map(self.numHexes, partyList, enemyList, graphicsViewer=graphicsViewer)
        initList = {x:(r.randint(1,20) + x.initMod) for x in self.totalList}
        self.sortedInitList = dict(sorted(initList.items(), key = lambda x:x[1], reverse=True))
        self.curTurn = 0
        self._turn_removed = False
        self._wrap_pending = False
        self.graphicsViewer = graphicsViewer
        # interactive_actors is injected by SimController.set_interactive_actors().
        # Default: all party members are interactive, all enemies are automated.
        if not hasattr(self, 'interactive_actors'):
            self.interactive_actors = {a.name for a in self.party2List}

    def nextTurn(self):
        self.removeDeadActors()
        if not self.sortedInitList:
            return
        # If the active actor died, cleanup already selected the next survivor.
        if not getattr(self, '_turn_removed', False):
            curActor = list(self.sortedInitList)[self.curTurn]
            curIndex = self.graphicsViewer.character_objs.index(curActor)
            item = self.graphicsViewer.character_items[curIndex]
            item.setPixmap(self.graphicsViewer.remove_red_outline(item.pixmap()))
            self.curTurn += 1

        self._turn_removed = False
        if self.curTurn >= len(self.sortedInitList) or getattr(self, '_wrap_pending', False):
            # New round starts — tick persistent spell durations.
            self._wrap_pending = False
            self.curTurn = 0
            expired = tick_persistent_spells(self.map)
            for ps in expired:
                self.graphicsViewer.remove_persistent_zone(ps.spell_name)

        if len(self.sortedInitList) == 0:
            return

        # Update red outline to new actor
        curActor = list(self.sortedInitList)[self.curTurn]
        self.graphicsViewer.setCurTurn(curActor)
        curIndex = self.graphicsViewer.character_objs.index(curActor)
        item = self.graphicsViewer.character_items[curIndex]
        pixMap = item.pixmap()
        removeOutline = self.graphicsViewer.addRedOutline(pixMap)
        item.setPixmap(removeOutline)

    def calcTurn(self):
        """Advance the encounter until the next interactive actor's turn.

        Uses an iterative loop instead of recursion to avoid Python stack
        overflow when many automated actors act in a row.
        Returns the interactive turn object when an interactive actor is
        reached, or None when combat ends.
        """
        _MAX_AUTO_STEPS = 10000  # safety valve

        for _step in range(_MAX_AUTO_STEPS):
            if len(self.sortedInitList) == 0:
                return None

            actor = list(self.sortedInitList)[self.curTurn]
            self.map.combatLog('Current Turn:' + str(self.curTurn) + '\n\t' + actor.name)

            # Reset per-turn action economy
            actor.hasAction = True
            actor.hasBonusAction = True

            for healthCheck in list(self.sortedInitList.keys()):
                dprint('\t\t', healthCheck.name, healthCheck.health)

            can_act = begin_turn(actor, self.map)
            self.removeDeadActors()
            if not self.sortedInitList:
                return None

            if not self.map.enemy or not self.map.party:
                return None
            interactive = actor.name in getattr(self, 'interactive_actors', set())
            turn = takeTurn(actor, self.map, interactive=interactive) if can_act else None
            if interactive and turn is not None:
                return turn
            end_turn(actor, self.map)
            self.removeDeadActors()
            for enemy in legendary_responders(actor, self.map):
                enemy.takeLegAction(self.map)
                self.removeDeadActors()
            self.nextTurn()

        dprint("calcTurn: hit max auto-step limit — returning None")
        return None

    def removeDeadActors(self):
        map = self.map
        from engine import battlefield
        if not hasattr(self, 'sortedInitList'):
            return []
        battlefield.sync(map, self.sortedInitList, self)
        totalList = map.party + map.enemy
        deadActors = [actor for actor in totalList if not actor.alive]
        if len(deadActors) >= 1:
            order = list(self.sortedInitList)
            if order:
                # Count survivors before the active slot. This is the active
                # actor's new index, or its successor's index if it died.
                self.curTurn = min(self.curTurn, len(order) - 1)
                if not order[self.curTurn].alive:
                    self._turn_removed = True
                self.curTurn = sum(1 for a in order[:self.curTurn] if a.alive)
            for deadActor in deadActors:
                dprint(deadActor.name, 'is dead')
                self.map.combatLog(deadActor.name + ' has died!')
                if deadActor in map.party:
                    map.party.remove(deadActor)
                else:
                    map.enemy.remove(deadActor)
                # Clear ALL footprint hexes (multi-hex actors occupy multiple coords)
                for coord in list(map.arrayCenters):
                    if map.arrayCenters[coord] is deadActor:
                        map.arrayCenters[coord] = ''
                self.sortedInitList.pop(deadActor, None)
                if deadActor in self.graphicsViewer.character_objs:
                    charIndex = self.graphicsViewer.character_objs.index(deadActor)
                    dead_item = self.graphicsViewer.character_items[charIndex]
                    self.graphicsViewer.scene.removeItem(dead_item)
                    # Clean up pixmap caches so loadFromEncounter won't ghost this actor
                    self.graphicsViewer._clean_pixmaps.pop(dead_item, None)
                    self.graphicsViewer._original_pixmaps.pop(dead_item, None)
                    del self.graphicsViewer.character_items[charIndex]
                    del self.graphicsViewer.character_objs[charIndex]
            if self.curTurn >= len(self.sortedInitList):
                self.curTurn = 0
                self._wrap_pending = bool(self.sortedInitList)

        if self.sortedInitList and getattr(map, 'refreshTokens', False):
            self.graphicsViewer.loadFromEncounter(self)
            map.refreshTokens = False
        battlefield.sync_overlays(map, self.graphicsViewer)
        return deadActors
