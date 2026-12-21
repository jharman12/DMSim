import random as r
import math
from engine import utils
import sys
import pathlib

_root = pathlib.Path(__file__).parent.parent.parent
if getattr(sys, 'frozen', False):
    import app_paths as _ap
    _root = _ap.APP_ROOT
sys.path.insert(1, str(_root))

from engine.combat import takeReaction
from engine.utils import dprint

class Map:
    def __init__(self, numHex, partyList, enemyList, graphicsViewer=None):
        self.numHex = numHex
        self.graphicsViewer = graphicsViewer
        self.combatLog = None
        
        ##dprint('defining array')
        if graphicsViewer is not None:
            self.defineArrayGrid(numHex)
        else:
            self.defineArrayGrid(numHex, 1, 0.5)
        ##dprint('distance')
        #self.distanceCalc(0,23)

        self.party = partyList
        self.enemy = enemyList
        self.walls: set = set()           # (col, row) coord tuples for impassable wall hexes
        self.wall_data: dict = {}         # coord → {'hp': None, 'ac': None, 'color': '#707070', 'destructible': False}
        self.persistent_spells: list = [] # active PersistentSpell zones
        self.populateMap(self.party, self.enemy)
        
        #dprint('spawns as')
        self.printCurrMap()
        #self.moveToNearest(Ephraim, Arabella)
        
 
    def __setstate__(self, state):
        self.__dict__.update(state)
        # Older .dmsave files predate reverse coordinate indices and wall metadata.
        self.__dict__.setdefault("wall_data", {})
        self.__dict__.setdefault("walls", set())
        self.__dict__.setdefault("persistent_spells", [])
        if "_coord_idx" not in state or "_coord_list" not in state:
            self._rebuild_coord_cache()

    def __getstate__(self):
        # Terrain distances are derived, so never duplicate them in undo or saves.
        state = self.__dict__.copy()
        state.pop('_terrain_distances', None)
        return state

    def _walk_path(self, mover, start, destination, limit):
        """Shortest affordable route. Every occupied hex must clear terrain."""
        from collections import deque
        from engine.size_utils import get_size_cat, compute_footprint
        size = get_size_cat(mover)
        enemies = self.enemy if mover in self.party else self.party
        queue = deque([(start, 0)])
        parent = {start: None}
        while queue:
            current, cost = queue.popleft()
            if current == destination:
                route = []
                while current != start:
                    route.append(current)
                    current = parent[current]
                return route[::-1]
            if cost >= limit:
                continue
            for index in self._neighbors_of(current):
                step = self._coord_list[index]
                if step in parent:
                    continue
                cells = compute_footprint(step, size, self)
                if any(c in self.walls or self.arrayCenters[c] in enemies for c in cells):
                    continue
                parent[step] = current
                queue.append((step, cost + 1))
        return None

    def _leave_reach(self, mover, departing, entering):
        """Offer reactions before the exact step that leaves melee reach."""
        from engine.size_utils import get_actor_footprint_coords
        enemies = self.enemy if mover in self.party else self.party
        for threat in enemies:
            if not getattr(threat, "reaction", False) or not threat.alive:
                continue
            reach = max((w.range for w in threat.weaponList if w.attackType == "Melee"), default=0)
            if not reach:
                continue
            footprint = get_actor_footprint_coords(threat, self)

            def within(cells):
                return any(self.distanceCalc(self._coord_idx[a], self._coord_idx[b]) * 5 <= reach
                           for a in footprint for b in cells)

            if within(departing) and not within(entering):
                takeReaction(threat, self, mover)
                if not mover.alive or mover.health <= 0:
                    break

    def moveActor(self, mover, coord, *, budget_hexes=None, movement="walk"):
        """Validate the route before stepping. Forced moves and teleports never provoke."""
        from engine import forms
        from engine.size_utils import get_size_cat, compute_footprint, get_actor_anchor
        if movement not in ("walk", "forced", "teleport"):
            raise ValueError("Unknown movement type")
        origin = get_actor_anchor(mover, self)
        if origin is None or coord not in self._coord_idx:
            return False
        size = get_size_cat(mover)
        if budget_hexes is None:
            budget_hexes = int(mover.speed / 5)
        destination = compute_footprint(coord, size, self)
        if any(c in self.walls or self.arrayCenters[c] not in ("", mover) for c in destination):
            return False
        from engine import steeds
        phasable = movement == "walk" and steeds.can_phase(mover)
        if movement == "teleport":
            route = [coord]
        elif phasable:
            route = steeds.path(mover, self, coord, budget_hexes)
        else:
            route = self._walk_path(mover, origin, coord, budget_hexes)
        if route is None:
            return False

        cells = [c for c, occupant in self.arrayCenters.items() if occupant is mover]
        # Friendly pass-through is permitted, but never overwrite a token
        # permanently or stop on its occupied hex if the mover drops.
        covered = {}
        last_open = origin
        moved = 0
        for step in route:
            entering = compute_footprint(step, size, self)
            if movement == "walk" and not forms.disengaged(mover):
                self._leave_reach(mover, cells, entering)
                if not getattr(mover, "alive", True) or getattr(mover, "health", 1) <= 0:
                    break
            for c in cells:
                self.arrayCenters[c] = covered.get(c, "")
            covered = {c: self.arrayCenters[c] for c in entering if self.arrayCenters[c] != ""}
            for c in entering:
                self.arrayCenters[c] = mover
            cells = entering
            mover._anchor_coord = step
            moved += 1
            if phasable and (step in self.walls or any(v is not mover.steed for v in covered.values())):
                moved += 1
                steeds.enter(mover, self)
            elif not covered:
                last_open = step
            if movement == "walk":
                forms.movement(mover, self)
            else:
                from engine import traps
                traps.movement(mover, self)
            if mover._anchor_coord != step:
                # A trap has already relocated the token. Never resume the old path.
                for c, token in covered.items():
                    if self.arrayCenters[c] == "":
                        self.arrayCenters[c] = token
                last_open = mover._anchor_coord
                cells = compute_footprint(last_open, size, self)
                covered = {}
                break
            if (not getattr(mover, "alive", True) or getattr(mover, "health", 1) <= 0
                    or (movement == "walk" and (mover.speed == 0 or getattr(mover, "restrained", None)))):
                break
        if covered or (phasable and mover._anchor_coord in self.walls):
            for c in cells:
                self.arrayCenters[c] = covered.get(c, "")
            self.repositionActor(mover, last_open)
            cells = compute_footprint(last_open, size, self)
        mover.last_walk = (origin, last_open, moved if movement == "walk" else 0)
        if origin != last_open and self.graphicsViewer is not None:
            index = self.convertToViewerCoords(last_open)
            self.graphicsViewer.moveActor(mover, index, [self.convertToViewerCoords(c) for c in cells])
        if origin != last_open:
            from engine.campaign_magic import check_links
            if movement == "walk" and getattr(mover, "mounted", False):
                mover.mounted = steeds.follow_rider(mover, self)
            check_links(mover, self)
        return last_open == coord

    def movement_cost(self, actor, start_index, end_index):
        """Actual walked steps, including detours around walls and large footprints."""
        from engine.targeting import _bfs_cost_from
        last = getattr(actor, "last_walk", None)
        if last and last[:2] == (self._coord_list[start_index], self._coord_list[end_index]):
            return last[2]
        return _bfs_cost_from(start_index, self).get(end_index, 0)

    def dashActor(self, mover, targetCoord):
        """Move mover up to double-speed toward targetCoord, following the
        wall-aware BFS path rather than a straight line."""
        from engine.targeting import _bfs_path_dest, _bfs_cost_from, calcMoveHexes
        from engine.size_utils import get_actor_anchor
        dprint(mover.name, ' is taking the dash action to ', targetCoord)

        moverCoord = get_actor_anchor(mover, self)
        if moverCoord is None:
            return
        start_idx  = self._coord_idx[moverCoord]
        target_idx = self._coord_idx.get(targetCoord)
        if target_idx is None:
            return

        speed_hexes = int(mover.speed / 5) * 2  # dash = double movement
        dest_idx = _bfs_path_dest(start_idx, target_idx, speed_hexes, self)
        if dest_idx is None or dest_idx == start_idx:
            return

        best_coord = self._coord_list[dest_idx]
        if self.arrayCenters.get(best_coord) not in ('', mover):
            best_coord = self.nearestFreeHex(start_idx, dest_idx, actor=mover)
            # A crowded landing can force the nearest free neighbor past the
            # dash budget or behind a wall. Pick a reachable alternative.
            available = calcMoveHexes(mover, self, type='dash')
            if self._coord_idx[best_coord] not in available or best_coord == moverCoord:
                costs = _bfs_cost_from(target_idx, self)
                best = min(available, key=lambda i: costs.get(i, math.inf), default=start_idx)
                if best == start_idx:
                    return
                best_coord = self._coord_list[best]

        self.moveActor(mover, best_coord, budget_hexes=speed_hexes)
        

    def moveToNearest(self, mover, target):
        if mover == target:
            return
        dprint(mover, target)
        moverLoc = [i for i in self.arrayCenters if self.arrayCenters[i] == mover][0]
        
        Arabella = target
        moverIndex = list(self.arrayCenters).index(moverLoc)
        Arabella = list(self.arrayCenters).index(Arabella)

        moverNew = self.nearestFreeHex(moverIndex, Arabella, actor=mover)
        self.moveActor(mover, moverNew)

    def repositionActor(self, actor, coord):
        """Directly reposition actor to coord with no speed check, reactions, or effects.

        For pre-combat actor placement only. If the full footprint doesn't fit
        at coord (another actor is already there), the call is silently ignored.
        """
        from engine.size_utils import get_size_cat, compute_footprint, can_place_footprint

        size_cat = get_size_cat(actor)
        if not can_place_footprint(coord, size_cat, self, actor):
            return

        # Clear old footprint
        for c in [c for c, v in self.arrayCenters.items() if v is actor]:
            self.arrayCenters[c] = ''

        # Place new footprint
        new_footprint = compute_footprint(coord, size_cat, self)
        for c in new_footprint:
            if c in self.arrayCenters:
                self.arrayCenters[c] = actor
        actor._anchor_coord = coord

    def defineArrayGrid(self, heightNumber, height=None, width=None):
        """
        Initialize the hexagonal grid.
        When a graphicsViewer is provided the traversal matches drawHexGrid
        exactly (same start, same boundaries) so every model index i maps
        to view index i with no conversion required.
        """
        if self.graphicsViewer is not None:
            map_rect = self.graphicsViewer.map_item.boundingRect()
            height = map_rect.height()
            width = map_rect.width()
        else:
            if height is None or width is None:
                height = 1
                width = 0.5

        dprint(height, width)
        r = height / (2 * (1 + (heightNumber - 1) * 2 * math.cos(math.pi * 60 / 180)))
        self.radius = r
        a = 2 * math.pi / 6
        x_mod = r * (1 + math.cos(a))
        y_mod = r * math.sin(a)

        self.arrayCenters = {}

        if self.graphicsViewer is not None:
            # Start at the same pixel as drawHexGrid so indices are identical.
            # Coords are normalised relative to origin so first hex is always (0,0).
            origin_x = r
            origin_y = r * math.sin(a)
            x, y = origin_x, origin_y
            inner_limit = width + r        # matches drawHexGrid: <= width + startingPoint[0] + r
            outer_limit = height           # matches drawHexGrid: y + r*sin <= height + 2*startingPoint[1]
        else:
            # Headless / test mode: plain (0,0) origin, original boundaries.
            origin_x, origin_y = 0.0, 0.0
            x, y = 0.0, 0.0
            inner_limit = width
            outer_limit = height

        while y + r * math.sin(a) <= outer_limit:
            previousY = y
            previousX = x
            j = 0
            while x + r * (1 + math.cos(a)) <= inner_limit:
                coord = (self.col_round((x - origin_x) / x_mod),
                         self.col_round((y - origin_y) / y_mod))
                self.arrayCenters[coord] = ''
                x += r * (1 + math.cos(a))
                y += (-1) ** j * r * math.sin(a)
                j += 1
            x = previousX
            y = previousY
            y += 2 * r * math.sin(a)

        self._rebuild_coord_cache()

    def _rebuild_coord_cache(self):
        """Rebuild the cached coord list and reverse-index dict.
        Called once after defineArrayGrid; keys are stable after that."""
        self._coord_list: list = list(self.arrayCenters.keys())
        self._coord_idx: dict = {c: i for i, c in enumerate(self._coord_list)}
        self.__dict__.pop('_terrain_distances', None)

    def _neighbors_of(self, coord: tuple) -> list:
        """Return index list of the (up to 6) hex-adjacent coords using O(1) math.

        This map uses a doubled-height coordinate system where valid hexes always
        share the same parity (both col and row are even, or both are odd).
        The 6 neighbors all preserve parity:
          diagonal steps (±1, ±1) → distance = 1 + max(0,(1-1)/2) = 1
          vertical steps  (0,  ±2) → distance = 0 + max(0,(2-0)/2) = 1
        """
        col, row = coord
        candidates = [
            (col + 1, row + 1),
            (col + 1, row - 1),
            (col - 1, row + 1),
            (col - 1, row - 1),
            (col,     row + 2),
            (col,     row - 2),
        ]
        return [self._coord_idx[c] for c in candidates if c in self._coord_idx]

    def distanceCalc(self, index1, index2):
        return self.doubledHeight(self._coord_list[index1], self._coord_list[index2])

    def col_round(self, x):
        frac = x - math.floor(x)
        if frac <= 0.5: return math.floor(x)
        return math.ceil(x)
    def axial_to_cube(self, x, y):
        s = -x-y
        return [x,y,s]
    
    def oddq_to_axial(self, x, y):
        q = x
        r =  y - ((q + (q&1)))/2
        return [q, r]
    
    def axial_distance(self, a, b):
        '''
        a and b are (q1, r1) & (q2, r2)
        '''
        return (abs(a[0] - b[0]) + abs(a[0] + a[1] - b[0] + b[1]) + abs(a[1] - b[1])) /2 
    

    def doubledHeight(self, a, b):
        drow = abs(a[1] - b[1])
        dcol = abs(a[0] - b[0])
        return dcol + max(0, (drow - dcol)/2)
    
    def populateMap(self, party, enemy):
        from engine.size_utils import get_size_cat, compute_footprint, can_place_footprint

        if not self._coord_list or len(party) + len(enemy) > len(self._coord_list):
            raise ValueError("Not enough hexes for this roster. Increase grid density or reduce the roster.")
        totalParty = sum([x.size if isinstance(x.size, (int, float)) else 25 for x in party])
        totalEnemy = sum([x.size if isinstance(x.size, (int, float)) else 25 for x in enemy])
        partyEnemyRatio = totalParty / totalEnemy if totalEnemy else 1
        maxX = max(x[0] for x in self._coord_list)
        maxY = max(x[1] for x in self._coord_list)
        partyX = self.col_round(partyEnemyRatio * maxX / 2)
        if partyEnemyRatio > 1:
            newX = 1 - 1 / partyEnemyRatio
            partyX = self.col_round(newX * maxX)

        partySide = []
        enemySide = []
        walls = getattr(self, 'walls', set())
        for key in self.arrayCenters.keys():
            if key in walls:
                continue  # never spawn on a wall hex
            if key[0] <= partyX:
                partySide.append(key)
            else:
                enemySide.append(key)

        # Try the preferred side first. A crowded deployment may spill into
        # the opposite side, but must never drop an actor or shrink its footprint.
        from itertools import chain
        for side, preferred, alternate in ((party, partySide, enemySide), (enemy, enemySide, partySide)):
            for member in side:
                size_cat = get_size_cat(member)
                samples = (r.choice(preferred) for _ in range(500)) if preferred else ()
                for coord in chain(samples, preferred, alternate):
                    if not can_place_footprint(coord, size_cat, self):
                        continue
                    footprint = compute_footprint(coord, size_cat, self)
                    if not walls.isdisjoint(footprint):
                        continue
                    for c in footprint:
                        self.arrayCenters[c] = member
                    member._anchor_coord = coord
                    if self.graphicsViewer is not None:
                        indices = [self.convertToViewerCoords(c) for c in footprint]
                        self.graphicsViewer.moveActor(member, indices[0], indices)
                    break
                else:
                    raise ValueError(f"No space for {member.name}. Increase grid density or reduce the roster.")

    def neighbors(self, testCoord):
        """Return index list of adjacent hexes. O(6) using precomputed coord map."""
        return self._neighbors_of(testCoord)


    def nearestFreeHex(self, startIndex, endIndex, actor=None):
        from engine.size_utils import get_size_cat, can_place_footprint
        nearIndexList = self._neighbors_of(self._coord_list[endIndex])
        min_dist = 999999
        minIndex = -99

        # Determine if we need footprint-aware checks
        size_cat = get_size_cat(actor) if actor is not None else 'Medium'
        multi_hex = size_cat not in ('Tiny', 'Small', 'Medium')

        walls = getattr(self, 'walls', set())
        for index in nearIndexList:
            distance = self.distanceCalc(index, startIndex)
            coord = self._coord_list[index]
            if coord in walls:
                continue  # never return a wall hex
            if multi_hex:
                valid = can_place_footprint(coord, size_cat, self, actor)
            else:
                valid = self.arrayCenters[coord] == ''
            if valid and distance <= min_dist:
                min_dist = distance
                minIndex = index

        if minIndex == -99:
            minIndex = startIndex
            self.printCurrMap()
        return self._coord_list[minIndex]

    def convertToMyCoords(self, index):
        """Convert viewer index to map coordinates."""
        return self._coord_list[index]

    def convertToViewerCoords(self, coord):
        """Convert map coordinates to viewer index. O(1) via cached dict."""
        return self._coord_idx[coord]


    def printCurrMap(self):
        if not utils.DEBUG:
            return
        string = ''
        coordList = self._coord_list
        maxX = max(x[0] for x in self._coord_list)
        maxY = max(x[1] for x in self._coord_list)
        ##dprint(maxY)
        for y in range(maxY + 1):
            ##dprint(y)
            x = 0
            string += '\n'
            while x <= maxX:
                
                if x % 2 == 0 and y % 2 == 0:
                    coord = (x, y)
                    if self.arrayCenters[coord] == '':
                        input = '.'
                    elif self.arrayCenters[coord] == 'c': 
                        input = self.arrayCenters[coord]
                    else:
                        input = self.arrayCenters[coord].name[0]
                    string += input + '\t\t'
                elif x % 2 != 0 and y % 2 != 0:
                    coord = (x, y)
                    if self.arrayCenters[coord] == '':
                        input = '.'
                    elif self.arrayCenters[coord] == 'c': 
                        input = self.arrayCenters[coord]
                    else:
                        input = self.arrayCenters[coord].name[0]
                    string += '\t' + input + '\t'
                x += 1
        dprint(string)


        '''for coord in coordList:
            
            if self.arrayCenters[coord] == '':
                string += 'X' + '\t'
            else:
                string += self.arrayCenters[coord].name[0] + '\t'
                #dprint(self.arrayCenters[coord].name)
                self.neighbors(coord)
            if coord[0] == maxX:
                string += '\n'
        #dprint(string)'''

