"""
Combat resolution: turn AI, weapon attacks, spell casting, damage, reactions.
No Qt imports — fully testable.
"""
import re
from engine import rules, special, tactics, lifecycle, battlefield, environment
from dataclasses import dataclass
from typing import Optional

from engine.utils import safe_log, dprint
from engine.dice import rollDice, rollSave, rollDeathSave, printDeathSaves
from engine.targeting import (
    drawLine, coordWithinReach, moveWithingReach,
    bestSphere, bestLine2, bestSquare, bestCone, calcMoveHexes,
    _bfs_path_dest, _bfs_cost_from,
)
from engine.persistent import (
    create_persistent_spell, end_concentration, concentration_save,
)
from engine.size_utils import (
    get_actor_anchor_index, actor_min_distance, nearest_footprint_index,
    dedup_actor_list, get_actor_footprint_coords, get_size_cat, can_place_footprint,
    actor_to_actor_distance,
)


def _parse_range_ft(range_str: str) -> int:
    """Return the numeric feet value from a range string.

    'Self', 'Touch', or any string with no digits → 0.
    """
    nums = re.findall(r'\d+', range_str)
    return int(nums[0]) if nums else 0


@dataclass
class myAction:
    name: str
    type: str
    mod: float
    numHit: int
    currCoord: tuple
    moveCoord: tuple
    targets: list
    castCoord: Optional[tuple] = None
    area_coords: list = None  # all hex coords in the spell area (including empty hexes)
    action_type: str = 'action'  # 'action' or 'bonus_action'


def _unique_actors_from_coords(targets, arrayCenters):
    """Return a deduplicated list of actors from a list of coords.
    Multi-hex actors occupy multiple coords; each actor appears only once."""
    seen: set = set()
    result = []
    for coord in targets:
        occupant = arrayCenters.get(coord, '')
        if occupant == '':
            continue
        if id(occupant) not in seen:
            seen.add(id(occupant))
            result.append(occupant)
    return result


def _safe_move(actor, dest_coord, map_obj):
    """Move actor to dest_coord using footprint-aware validation.

    For multi-hex actors, if the full footprint doesn't fit at dest_coord,
    falls back to the nearest valid anchor instead.
    For small/medium actors, keeps existing moveToNearest logic.
    Never moves an actor onto a wall hex.
    """
    # Refuse to move onto any wall hex
    walls = getattr(map_obj, 'walls', set())
    if dest_coord in walls:
        return

    size_cat = get_size_cat(actor)
    if size_cat not in ('Tiny', 'Small', 'Medium'):
        if not can_place_footprint(dest_coord, size_cat, map_obj, actor):
            # Find nearest valid anchor around the destination
            dest_idx = map_obj._coord_idx[dest_coord]
            my_anchor = next((c for c, v in map_obj.arrayCenters.items() if v is actor), None)
            my_idx = map_obj._coord_idx[my_anchor] if my_anchor else dest_idx
            dest_coord = map_obj.nearestFreeHex(my_idx, dest_idx, actor=actor)
        my_anchor = next((c for c, v in map_obj.arrayCenters.items() if v is actor), None)
        if my_anchor != dest_coord:
            map_obj.moveActor(actor, dest_coord)
    else:
        dest_val = map_obj.arrayCenters.get(dest_coord, '')
        if dest_val != '' and dest_val is not actor:
            map_obj.moveToNearest(actor, dest_coord)
        elif dest_val is not actor:
            map_obj.moveActor(actor, dest_coord)



def removeDeadActors(map_obj, sortedInitList):
    battlefield.sync(map_obj, sortedInitList)
    totalList = map_obj.party + map_obj.enemy
    deadActors = [actor for actor in totalList if not actor.alive]
    for deadActor in deadActors:
        dprint(deadActor.name, 'is dead')
        if deadActor in map_obj.party:
            map_obj.party.remove(deadActor)
        else:
            map_obj.enemy.remove(deadActor)
        # Clear all footprint hexes (supports multi-hex actors)
        for coord in map_obj._coord_list:
            if map_obj.arrayCenters[coord] is deadActor:
                map_obj.arrayCenters[coord] = ''
        sortedInitList.pop(deadActor, None)
    return deadActors


def legendary_responders(actor, grid):
    """Offer one legendary response per other actor in both encounter modes."""
    for enemy in list(grid.enemy) + list(grid.party):
        if (enemy is not actor and grid.party and grid.enemy and enemy.alive
                and getattr(enemy, 'legActions', 0) > 0 and not enemy.cc
                and not rules.incapacitated(enemy)):
            yield enemy


def begin_turn(actor, grid):
    """Apply automatic effects once before either UI selection or AI planning."""
    from engine.persistent import apply_zone_to_actor
    if not getattr(grid, 'environmentReady', False):
        environment.prepare(grid)
        grid.environmentReady = True
    rules.start_turn(actor, grid)
    lifecycle.start(actor, grid)
    if actor.alive:
        special.delayed_hits(actor, grid)
    for zone in list(grid.persistent_spells):
        if actor.alive:
            apply_zone_to_actor(zone, actor, grid)
    if not actor.alive:
        return False
    if actor.cc:
        from_zone = len(actor.cc) > 3 and actor.cc[3] is True
        if from_zone or not actor.cc[1] or not rollSave(actor, actor.cc[1][0], actor.cc[2], grid, magical=True):
            actor.cc = []
        return False
    if rules.incapacitated(actor):
        safe_log(f'{actor.name} cannot act this turn', grid)
        return False
    return True


def takeTurn(actor, map_obj, interactive=False, gViewer=None):
    """
    AI turn decision function.
    Loops through every weapon and spell, decides best move/cast to maximise damage/healing.
    Returns [actor, map_obj, turnChoices, turnChoice] in interactive mode, else executes action.
    """
    dprint(gViewer)
    healDownedTeammate = []

    if actor.is_player:
        if 'deathSaves' in actor.status:
            rollDeathSave(actor, map_obj)
            if 'deathSaves' in actor.status or 'unconscious' in actor.status:
                dprint(actor.name, 'turn is skipped, in deathSaves or unconscious', actor.status)
                safe_log(
                    '\t' + actor.name + ' turn is skipped, in deathSaves or unconscious '
                    + str(actor.status), map_obj
                )
                return
        if 'unconscious' in actor.status:
            return
        if actor in map_obj.party:
            for mate in map_obj.party:
                if mate.alive and 'deathSaves' in mate.status:
                    dprint('Teammate', mate.name, 'is down at',
                          [x for x in map_obj._coord_list if map_obj.arrayCenters[x] == mate][0])
                    healDownedTeammate.append(
                        [x for x in map_obj._coord_list if map_obj.arrayCenters[x] == mate][0]
                    )


    # --- Restrained: speed is 0 this turn ---
    is_restrained = bool(getattr(actor, 'restrained', []) or getattr(actor, 'escape', None))
    effective_speed = 0 if rules.has_effect_rule(actor, 'oneActivity') else rules.movement(actor)

    if actor in map_obj.enemy:
        aTargets = 'party'
        hTargets = 'enemy'
        enemyList = dedup_actor_list([
            map_obj._coord_idx[i]
            for i in map_obj.arrayCenters.keys()
            if map_obj.arrayCenters[i] != '' and map_obj.arrayCenters[i] not in map_obj.enemy
        ], map_obj)
        partyList = dedup_actor_list([
            map_obj._coord_idx[i]
            for i in map_obj.arrayCenters.keys()
            if map_obj.arrayCenters[i] != '' and map_obj.arrayCenters[i] not in map_obj.party
        ], map_obj)

    if actor in map_obj.party:
        enemyList = dedup_actor_list([
            map_obj._coord_idx[i]
            for i in map_obj.arrayCenters.keys()
            if map_obj.arrayCenters[i] != '' and map_obj.arrayCenters[i] not in map_obj.party
        ], map_obj)
        partyList = dedup_actor_list([
            map_obj._coord_idx[i]
            for i in map_obj.arrayCenters.keys()
            if map_obj.arrayCenters[i] != '' and map_obj.arrayCenters[i] not in map_obj.enemy
        ], map_obj)
        hTargets = 'party'
        aTargets = 'enemy'

    if not interactive:
        # A kinetic bomb can be lifted but never killed. Avoid attacking it indefinitely.
        enemies = [i for i in enemyList if not getattr(map_obj.arrayCenters[map_obj._coord_list[i]], 'altitude', 0)
                   and not battlefield.covered(map_obj.arrayCenters[map_obj._coord_list[i]])]
        enemyList = enemies or enemyList
    if not enemyList:
        return
    myIndex = get_actor_anchor_index(actor, map_obj)
    if myIndex is None:
        myIndex = [
            map_obj._coord_idx[i]
            for i in map_obj.arrayCenters.keys()
            if map_obj.arrayCenters[i] is actor
        ][0]
    closest = 999
    distance = []
    for index in enemyList:
        dist = actor_min_distance(myIndex, map_obj.arrayCenters[map_obj._coord_list[index]], map_obj)
        distance.append(dist)
        if dist <= closest:
            closest = dist
            toAttack = map_obj.arrayCenters[map_obj._coord_list[index]]

    minDist = min(distance)
    closestGuy = map_obj.arrayCenters[map_obj._coord_list[enemyList[distance.index(minDist)]]]
    closestIndex = nearest_footprint_index(myIndex, closestGuy, map_obj)
    closestCoord = map_obj._coord_list[closestIndex]
    _actor_size_cat = get_size_cat(actor)
    _actor_multi_hex = _actor_size_cat not in ('Tiny', 'Small', 'Medium')
    _coords = map_obj._coord_list

    def _dest_valid(index):
        """True if this hex index is a valid movement destination for the actor."""
        coord = _coords[index]
        if _actor_multi_hex:
            return can_place_footprint(coord, _actor_size_cat, map_obj, actor)
        return map_obj.arrayCenters[coord] == '' or map_obj.arrayCenters[coord] is actor

    # BFS-reachable hexes — respects walls and actor footprint
    moveMatrix = [i for i in calcMoveHexes(actor, map_obj) if _dest_valid(i)]
    if not interactive and not effective_speed:
        moveMatrix = [myIndex]

    # Wall-aware BFS cost from the closest target.  Used to rank move candidates
    # by true path distance to the target rather than straight-line distance.
    _target_bfs_cost = _bfs_cost_from(closestIndex, map_obj, actor=actor)

    # (dist_from_me, bfs_dist_to_closest_target) for each reachable valid hex
    distanceMatrix = [
        (map_obj.distanceCalc(myIndex, index), _target_bfs_cost.get(index, 99999))
        for index in moveMatrix
    ]

    def _best_dest(target_index, weap_range_hexes):
        """Return the coord to move to in order to get as close as possible to
        target_index within the actor's movement range, routing around walls.

        Strategy:
        1. BFS-path toward target; if the destination step is a valid empty hex, use it.
        2. If the BFS destination is occupied by another actor, pick the reachable
           valid hex that minimises wall-aware BFS distance to the target.
        3. If BFS returns None (target unreachable this turn), still advance: pick
           the reachable valid hex closest by wall-aware BFS path to the target.
        4. If no moves at all, stay put.
        """
        dest_idx = _bfs_path_dest(myIndex, target_index, int(effective_speed / 5), map_obj)
        if dest_idx in moveMatrix and not environment.weighted(map_obj):
            return _coords[dest_idx]
        # BFS dest is None or occupied — use wall-aware BFS cost to rank candidates
        bfs_cost = (_target_bfs_cost if target_index == closestIndex
                    else _bfs_cost_from(target_index, map_obj, actor=actor))
        if moveMatrix:
            return _coords[min(moveMatrix, key=lambda idx: bfs_cost.get(idx, 99999))]
        return myCoord

    turnChoices = []
    myCoord = map_obj._coord_list[myIndex]

    for name, spec in getattr(actor, 'specialActions', {}).items():
        if rules.available(actor, name) and spec.get('timing') != 'legendary':
            score, aim, hits = special.suggest(actor, map_obj, spec)
            turnChoices.append(myAction(name, 'special', score, len(hits), myCoord,
                                        myCoord, hits, castCoord=aim,
                                        action_type=spec.get('timing', 'action')))
    for spec in getattr(actor, 'bonuses', []):
        if (rules.available(actor, spec['name']) and
                (spec['kind'] != 'hide' or environment.can_hide(actor, map_obj))):
            turnChoices.append(myAction(spec['name'], 'bonus', 1, 0, myCoord, myCoord, [],
                                        action_type='bonus_action'))

    # --- Weapon choices ---
    for weap in actor.weaponList:
        if not rules.available(actor, weap.name):
            continue
        avgDmg = 0
        if int(minDist) > int((int(weap.range) + int(effective_speed)) / 5):
            turnChoices.append(myAction(
                name=weap.name, type='Wdmg', mod=0, numHit=0,
                currCoord=map_obj._coord_list[myIndex],
                moveCoord=map_obj._coord_list[myIndex], targets=[]
            ))
            continue

        anyOpenSpot = [x for x in distanceMatrix if x[1] <= int(weap.range) / 5]
        if len(anyOpenSpot) == 0:
            # No reachable hex is within weapon range this turn — advance as
            # close as possible toward the target instead of standing still.
            newCoord = _best_dest(closestIndex, int(weap.range) / 5)
            turnChoices.append(myAction(
                name=weap.name, type='Wdmg', mod=0, numHit=0,
                currCoord=map_obj._coord_list[myIndex],
                moveCoord=newCoord, targets=[]
            ))
            continue

        newCoord = _best_dest(closestIndex, int(weap.range) / 5)

        if map_obj.walls and not environment.clear_path(map_obj, newCoord, closestCoord):
            visible = [i for i in moveMatrix if map_obj.distanceCalc(i, closestIndex) <= weap.range / 5
                       and environment.clear_path(map_obj, _coords[i], closestCoord)]
            if visible:
                newCoord = _coords[min(visible, key=lambda i: map_obj.distanceCalc(myIndex, i))]
            elif not interactive:
                continue
        if not actor.is_player:
            avgDmg = sum(sum(rules.adjusted(closestGuy, rules.weapon_parts(
                w, map_obj, average=True), weapon=w).values()) for w in rules.sequence(actor, weap)
                if minDist * 5 <= w.range + effective_speed)
        else:
            attackTimes = 1 + actor.twoAttacks
            if isinstance(weap.diceType, list):
                dice = int(re.findall(r'\d+', weap.diceType[0])[0]) if weap.diceType else 0
            else:
                dice = int(re.findall(r'\d+', weap.diceType)[0])
            diceCount = weap.diceCount
            avgDmg += attackTimes * (0.5 + weap.dmgMod + diceCount * dice / 2)

        turnChoices.append(myAction(
            name=weap.name, type='Wdmg', mod=avgDmg, numHit=1,
            currCoord=map_obj._coord_list[myIndex],
            moveCoord=newCoord, targets=[closestCoord]
        ))

    # --- Spell choices ---
    conditionsList = [
        'Blinded', 'Charmed', 'Deafened', 'Frightened', 'Grappled', 'Incapacitated',
        'Invisible', 'Paralyzed', 'Petrified', 'Poisoned', 'Prone', 'Restrained',
        'Stunned', 'Unconscious', 'Exhausted',
    ]
    dmgTypes = [
        'Acid', 'Bludgeoning', 'Cold', 'Fire', 'Force', 'Lightning', 'Necrotic',
        'Piercing', 'Poison', 'Psychic', 'Radiant', 'Slashing', 'Thunder',
    ]

    for spell in actor.spells.keys():
        if not actor.is_player:
            if actor.spells[spell][1]['combat'] == 'n' or actor.spells[spell][0] <= 0:
                continue
            myArea = actor.spells[spell][1]['area']
            myEffect = actor.spells[spell][1]['effect']
            myDice = actor.spells[spell][1]['dice']
            myRange = actor.spells[spell][1]['range']
            _spell_atype = 'bonus_action' if actor.spells[spell][1].get('time') == '1 Bonus Action' else 'action'
        else:
            _spell_time = actor.spells[spell].get('time', '1 Action')
            if (actor.spells[spell]['combat'] == 'n'
                    or 0 >= actor.spellSlots[str(actor.spells[spell]['lvl'])]
                    or _spell_time not in ("1 Action", "1 Bonus Action")):
                continue
            myArea = actor.spells[spell]['area']
            myEffect = actor.spells[spell]['effect']
            myDice = actor.spells[spell]['dice']
            myRange = actor.spells[spell]['range']
            _spell_atype = 'bonus_action' if _spell_time == '1 Bonus Action' else 'action'

        avgDmg = 0

        if myEffect == 'Healing':
            if myArea != '':
                pass  # area healing not yet implemented
            else:
                spellRange = _parse_range_ft(myRange) / 5

                # Build a distance matrix relative to the closest ally, not the closest enemy
                allyDistances = [map_obj.distanceCalc(myIndex, i) for i in partyList]
                if allyDistances:
                    closestAllyIndex = partyList[allyDistances.index(min(allyDistances))]
                else:
                    closestAllyIndex = myIndex
                allyDistanceMatrix = [
                    (map_obj.distanceCalc(myIndex, index), map_obj.distanceCalc(closestAllyIndex, index))
                    for index in range(len(map_obj._coord_list))
                    if map_obj.arrayCenters[map_obj._coord_list[index]] == ''
                ]

                anyOpenSpot = [
                    x for x in allyDistanceMatrix
                    if x[0] <= effective_speed / 5 and x[1] <= spellRange
                ]
                # Also allow casting if an ally is already within range from current position
                allyInRange = any(
                    map_obj.distanceCalc(myIndex, i) <= spellRange + effective_speed / 5
                    for i in partyList
                )
                if len(anyOpenSpot) == 0 and not allyInRange:
                    turnChoices.append(myAction(
                        name=spell, type='heal', mod=0, numHit=0,
                        currCoord=map_obj._coord_list[myIndex],
                        moveCoord=map_obj._coord_list[myIndex], targets=[],
                        action_type=_spell_atype
                    ))
                    continue
                dice = myDice
                if dice == ['']:
                    continue
                for di in dice:
                    if 'd' not in di:
                        avgDmg = int(re.findall(r'\d+', di)[0])
                        continue
                    diceCount = int(re.findall(r'\d+', di)[0])
                    diceDmg = int(re.findall(r'\d+', di)[1])
                    avgDmg += 0.5 + diceCount * diceDmg / 2

                hexLimit = spellRange + effective_speed / 5
                lowestMissingHealth = [0, [myCoord]]
                for index in partyList:
                    if map_obj.distanceCalc(myIndex, index) <= hexLimit:
                        person = map_obj.arrayCenters[map_obj._coord_list[index]]
                        mostHeal = min(avgDmg, person.maxHealth - person.health)
                        if mostHeal > lowestMissingHealth[0]:
                            lowestMissingHealth = [
                                mostHeal,
                                [i for i in map_obj.arrayCenters if map_obj.arrayCenters[i] == person]
                            ]

                reachLimit = spellRange
                if lowestMissingHealth[1][0] != myCoord:
                    moveToCoord = coordWithinReach(myCoord, lowestMissingHealth[1][0], reachLimit, map_obj)
                else:
                    moveToCoord = myCoord

                turnChoices.append(myAction(
                    name=spell, type='heal', mod=lowestMissingHealth[0], numHit=1,
                    currCoord=map_obj._coord_list[myIndex],
                    moveCoord=moveToCoord, targets=lowestMissingHealth[1],
                    action_type=_spell_atype
                ))

        if myArea != '':
            match myArea:
                case str(x) if 'sphere' in x:
                    numToHit = bestSphere(
                        actor, map_obj,
                        int(re.findall(r'\d+', myArea)[0]),
                        _parse_range_ft(myRange),
                        targets=aTargets
                    )
                case str(x) if 'cone' in x:
                    numToHit = bestCone(
                        actor, map_obj,
                        int(re.findall(r'\d+', myArea)[0]),
                        _parse_range_ft(myRange)
                    )
                case str(x) if 'line' in x:
                    numToHit = bestLine2(
                        actor, map_obj,
                        int(re.findall(r'\d+', myArea)[0]),
                        _parse_range_ft(myRange)
                    )
                case str(x) if 'square' in x:
                    numToHit = bestSquare(
                        actor, map_obj,
                        int(re.findall(r'\d+', myArea)[0]),
                        _parse_range_ft(myRange)
                    )

            if myEffect in dmgTypes:
                dice = myDice
                for di in dice:
                    diceCount = int(re.findall(r'\d+', di)[0])
                    diceDmg = int(re.findall(r'\d+', di)[1])
                    avgDmg += 0.5 + diceCount * diceDmg / 2

                if len(numToHit) == 2:
                    turnChoices.append(myAction(
                        name=spell, type='Sdmg', mod=0, numHit=0,
                        currCoord=map_obj._coord_list[myIndex],
                        moveCoord=map_obj._coord_list[myIndex], targets=[],
                        action_type=_spell_atype
                    ))
                else:
                    reachLimit = _parse_range_ft(myRange) / 5
                    moveToCoord = coordWithinReach(myCoord, numToHit[2], reachLimit, map_obj)
                    turnChoices.append(myAction(
                        name=spell, type='Sdmg', mod=numToHit[0] * avgDmg, numHit=numToHit[0],
                        currCoord=map_obj._coord_list[myIndex],
                        moveCoord=moveToCoord, castCoord=numToHit[2], targets=numToHit[3],
                        action_type=_spell_atype
                    ))

            elif myEffect in conditionsList:
                if len(numToHit) == 2:
                    turnChoices.append(myAction(
                        name=spell, type='cc', mod=0, numHit=0,
                        currCoord=map_obj._coord_list[myIndex],
                        moveCoord=map_obj._coord_list[myIndex], targets=[],
                        action_type=_spell_atype
                    ))
                else:
                    reachLimit = _parse_range_ft(myRange) / 5
                    moveToCoord = coordWithinReach(myCoord, numToHit[2], reachLimit, map_obj)
                    turnChoices.append(myAction(
                        name=spell, type='cc', mod=numToHit[0] * avgDmg * 20, numHit=numToHit[0],
                        currCoord=map_obj._coord_list[myIndex],
                        moveCoord=moveToCoord, castCoord=numToHit[2], targets=numToHit[3],
                        action_type=_spell_atype
                    ))
        else:
            hexLimit = (_parse_range_ft(myRange) / 5) + effective_speed / 5
            distance_hits = [index for index in enemyList if map_obj.distanceCalc(myIndex, index) <= hexLimit]
            anyOpenSpot = [
                x for x in distanceMatrix
                if x[0] <= effective_speed / 5 and x[1] <= _parse_range_ft(myRange) / 5
            ]
            if len(anyOpenSpot) == 0:
                turnChoices.append(myAction(
                    name=spell, type='Sdmg', mod=0, numHit=0,
                    currCoord=map_obj._coord_list[myIndex],
                    moveCoord=map_obj._coord_list[myIndex], targets=[],
                    action_type=_spell_atype
                ))
                continue
            if len(distance_hits) == 0:
                turnChoices.append(myAction(
                    name=spell, type='Sdmg', mod=0, numHit=0,
                    currCoord=map_obj._coord_list[myIndex],
                    moveCoord=map_obj._coord_list[myIndex], targets=[],
                    action_type=_spell_atype
                ))
            elif myEffect in dmgTypes:
                dice = myDice
                for di in dice:
                    diceCount = int(re.findall(r'\d+', di)[0])
                    diceDmg = int(re.findall(r'\d+', di)[1])
                    avgDmg += 0.5 + diceCount * diceDmg / 2

                reachLimit = _parse_range_ft(myRange) / 5
                if reachLimit >= actor.optRange:
                    moveToCoord = coordWithinReach(myCoord, closestCoord, actor.optRange, map_obj)
                    if map_obj.distanceCalc(
                        map_obj._coord_idx[moveToCoord],
                        map_obj._coord_idx[myCoord]
                    ) > effective_speed / 5:
                        moveToCoord = coordWithinReach(myCoord, closestCoord, reachLimit, map_obj)
                else:
                    moveToCoord = coordWithinReach(myCoord, closestCoord, reachLimit, map_obj)

                turnChoices.append(myAction(
                    name=spell, type='Sdmg', mod=avgDmg, numHit=1,
                    currCoord=map_obj._coord_list[myIndex],
                    moveCoord=moveToCoord, targets=[closestCoord],
                    action_type=_spell_atype
                ))
            elif myEffect in conditionsList:
                reachLimit = _parse_range_ft(myRange) / 5
                if reachLimit >= actor.optRange:
                    moveToCoord = coordWithinReach(myCoord, closestCoord, actor.optRange, map_obj)
                    if map_obj.distanceCalc(
                        map_obj._coord_idx[moveToCoord],
                        map_obj._coord_idx[myCoord]
                    ) > effective_speed / 5:
                        moveToCoord = coordWithinReach(myCoord, closestCoord, reachLimit, map_obj)
                else:
                    moveToCoord = coordWithinReach(myCoord, closestCoord, reachLimit, map_obj)

                turnChoices.append(myAction(
                    name=spell, type='cc', mod=1, numHit=1,
                    currCoord=map_obj._coord_list[myIndex],
                    moveCoord=moveToCoord, targets=[closestCoord],
                    action_type=_spell_atype
                ))

    if 'Burning' in getattr(actor, 'timedEffects', {}):
        turnChoices.append(myAction('Extinguish Flames', 'extinguish', 5, 0, myCoord, myCoord, []))
    if 'Slimed' in getattr(actor, 'timedEffects', {}):
        turnChoices.append(myAction('Scrape Off Slime', 'scrape', 26, 0, myCoord, myCoord, []))
    if battlefield.nearby_remains(actor, map_obj):
        turnChoices.append(myAction('Create Specter', 'raise_spirit', 30, 0, myCoord, myCoord, []))
    if battlefield.merge_target(actor, map_obj):
        turnChoices.append(myAction('Merge', 'merge', 35, 0, myCoord, myCoord, []))

    # --- Break Free (Restrained) ---
    # If the actor is Restrained they can spend their action trying to escape.
    # The AI will choose this if they can't meaningfully act from their current position
    # (best current action mod == 0) OR if breaking free is estimated to be more valuable.
    if is_restrained:
        save_type, break_dc = ('Strength', actor.escape[1]) if getattr(actor, 'escape', None) else actor.restrained[:2]
        # Estimate average weapon damage the actor could deal if free (with full movement).
        best_current = max((float(c.mod) for c in turnChoices), default=0)
        if actor.is_player:
            avg_weapon_dmg = max((w.diceCount * (int(w.diceType.lstrip('d')) + 1) / 2 + w.dmgMod
                                  for w in actor.weaponList), default=0) * (1 + actor.twoAttacks)
        else:
            avg_weapon_dmg = max((sum(monster_weapon_average(w) for w in rules.sequence(actor, main))
                                  for main in actor.weaponList), default=0)
        # Rough break-free value: expected damage if freed (discounted by ~50% chance to fail save)
        break_free_mod = avg_weapon_dmg * 0.6 if avg_weapon_dmg > 0 else 0.5
        # Only add if meaningful OR if no current options
        if interactive or best_current == 0 or break_free_mod > best_current * 0.8:
            turnChoices.append(myAction(
                name=f'Break Free (DC {break_dc} {save_type})',
                type='break_free', mod=break_free_mod, numHit=0,
                currCoord=myCoord, moveCoord=myCoord, targets=[]
            ))

    # Pick best action
    turnChoices.append(myAction(
        name='dash', type='dash', mod=0, numHit=0,
        currCoord=myCoord, moveCoord=closestCoord, targets=closestCoord
    ))
    best = 0
    turnChoice = myAction(
        name='dash', type='dash', mod=0, numHit=0,
        currCoord=myCoord, moveCoord=closestCoord, targets=closestCoord
    )
    for choice in turnChoices:
        if choice.action_type == 'action' and float(choice.mod) >= float(best):
            best = choice.mod
            turnChoice = choice

    # Override: prioritise healing a downed teammate
    if len(healDownedTeammate) != 0:
        mostHealing = 0
        for choice in turnChoices:
            if (choice.action_type == 'action' and choice.type == 'heal'
                    and float(choice.mod) >= float(mostHealing)
                    and float(choice.mod) != 0
                    and any(x in healDownedTeammate for x in choice.targets)):
                dprint('Prioritizing healing downed teammate!')
                mostHealing = choice.mod
                turnChoice = choice

    dprint(turnChoice, "before interactive check")

    if not interactive:
        bonuses = [c for c in turnChoices if c.action_type == 'bonus_action']
        before = next((c for c in bonuses if c.type == 'bonus'), None)
        if any(c.type == 'special' and c.mod > 0 for c in bonuses):
            before = None
        if (before and actor.hasBonusAction and 'Slowed' not in actor.timedEffects and 'Goo' not in actor.timedEffects
                and not rules.has_effect_rule(actor, 'oneActivity') and doAction(actor, map_obj, before)):
            # Extra movement changes range and legal targets.
            if before.currCoord != map_obj._coord_list[get_actor_anchor_index(actor, map_obj)]:
                return takeTurn(actor, map_obj)
        doAction(actor, map_obj, turnChoice)
        if actor.alive and actor.hasBonusAction:
            for c in bonuses:
                if c.type == 'special':
                    c.mod, c.castCoord, c.targets = special.suggest(actor, map_obj, actor.specialActions[c.name])
            best_bonus = max(bonuses, key=lambda c: float(c.mod), default=None)
            if best_bonus and float(best_bonus.mod) > 0:
                if best_bonus.type in ('Sdmg', 'cc', 'heal'):
                    best_bonus.moveCoord = map_obj._coord_list[get_actor_anchor_index(actor, map_obj)]
                doAction(actor, map_obj, best_bonus)
    else:
        map_obj.graphicsViewer.setCurMoveCoords(moveMatrix)
        return [actor, map_obj, turnChoices, turnChoice]


def chooseAction(actor, map_obj, turnChoices, turnChoice):
    """CLI fallback for interactive CLI play (not GUI)."""
    from engine.utils import stringToTuple

    for action in turnChoices:
        dprint(
            '\t', action.mod, ':', action.name, 'will do',
            'hitting', action.numHit, 'enemies if you move from',
            action.currCoord, 'to', action.moveCoord
        )
    user_action = input("Choose action\n")
    choice = False
    for action in turnChoices:
        if action.name.lower() == user_action.lower():
            choice = action

    if not choice:
        dprint("Your choice does not match a possible action. Try again.")
        chooseAction(actor, map_obj, turnChoices, turnChoice)
        return

    override_Target = input(
        "Would you like to override the target of action? (yes, no). Current Target = "
        + str(choice.targets) + '\n'
    )
    if override_Target == 'yes':
        for coord in map_obj.arrayCenters:
            if map_obj.arrayCenters[coord] != '':
                dprint('\t', map_obj.arrayCenters[coord].name, " at ", coord)
        newTarget = stringToTuple(input("New coords of target?\n"))
        choice.targets = [newTarget]

    override_Move = input("Would you like to override moveCoords? (yes or no)\n")
    if override_Move == 'yes':
        newMove = stringToTuple(input("New coords to move to?"))
        choice.moveCoord = newMove

    doAction(actor, map_obj, choice)


def _doBreakFree(actor, map_obj, turnChoice):
    """Actor spends their action trying to break free from the Restrained condition."""
    if getattr(actor, 'escape', None):
        effect, dc, _ = actor.escape
        mod = (max(actor.modDict[k] for k in ('Strength', 'Dexterity')) - 10) // 2
        rolls = rollDice(2 if 'Poisoned' in actor.timedEffects or environment.sun_penalty(actor, map_obj)
                         else 1, 20, map_obj, 'Escape', actor.name)
        if min(rolls) + mod >= dc:
            source = actor.effectSources.get(effect)
            rules.clear(actor, effect)
            if getattr(source, 'objectSpec', {}).get('escape'):
                lifecycle.die(source, map_obj)
            safe_log(f'{actor.name} escapes {effect}', map_obj)
        return
    save_type, dc = actor.restrained[0], actor.restrained[1]
    safe_log(f'\t{actor.name} attempts to break free! ({save_type} DC {dc})', map_obj)
    failed = rollSave(actor, save_type, dc, map_obj, legendary=False)
    if not failed:
        actor.restrained = []
        safe_log(f'\t{actor.name} breaks free from Restrained!', map_obj)
    else:
        safe_log(f'\t{actor.name} fails to break free and remains Restrained.', map_obj)


def doAction(actor, map_obj, turnChoice):
    if not actor.alive or actor.health <= 0 or rules.incapacitated(actor):
        return False
    if turnChoice.type == 'special':
        spec = actor.specialActions[turnChoice.name]
        if spec.get('timing', 'action') != turnChoice.action_type:
            return False
    budget = 'hasBonusAction' if getattr(turnChoice, 'action_type', '') == 'bonus_action' else 'hasAction'
    if rules.has_effect_rule(actor, 'oneActivity'):
        if getattr(actor, 'movedThisTurn', False) or turnChoice.type == 'dash':
            return False
        current = map_obj._coord_list[get_actor_anchor_index(actor, map_obj)]
        if turnChoice.moveCoord != current:
            return False
    if not getattr(actor, budget, True):
        return False
    spell = turnChoice.type in ('Sdmg', 'cc', 'heal')
    if spell:
        data = actor.spells[turnChoice.name]
        level = int((data if actor.is_player else data[1]).get('lvl') or 0)
        if ((budget == 'hasBonusAction' and getattr(actor, 'castLevelled', False))
                or (level and getattr(actor, 'castBonusSpell', False))):
            return False
    if _resolve_action(actor, map_obj, turnChoice) is False:
        return False
    if spell and level:
        actor.castLevelled = True
    if spell and budget == 'hasBonusAction':
        actor.castBonusSpell = True
    setattr(actor, budget, False)
    if ('Slowed' in getattr(actor, 'timedEffects', {}) or 'Goo' in getattr(actor, 'timedEffects', {})
            or rules.has_effect_rule(actor, 'oneActivity')):
        actor.hasAction = actor.hasBonusAction = False
    return True


def _resolve_action(actor, map_obj, turnChoice):
    safe_log('\tAction: ' + turnChoice.name, map_obj)

    if turnChoice.type == 'bonus':
        spec = next(s for s in actor.bonuses if s['name'] == turnChoice.name)
        return tactics.bonus(actor, map_obj, spec, turnChoice.castCoord)
    if turnChoice.type == 'special':
        return special.resolve(actor, map_obj, turnChoice.name, turnChoice.castCoord)

    if turnChoice.type == 'dash':
        map_obj.dashActor(actor, turnChoice.moveCoord)
        return

    if turnChoice.type == 'extinguish':
        rules.clear(actor, 'Burning')
        return
    if turnChoice.type == 'scrape':
        rules.clear(actor, 'Slimed')
        return
    if turnChoice.type == 'raise_spirit':
        return battlefield.raise_spirit(actor, map_obj)
    if turnChoice.type == 'merge':
        return battlefield.merge(actor, map_obj)
    if turnChoice.type == 'break_free':
        _doBreakFree(actor, map_obj, turnChoice)
        return

    dprint(actor.name, 'is taking action', turnChoice.type, 'with', turnChoice.name)

    if turnChoice.type == 'Wdmg':
        weaponChoice = [x for x in actor.weaponList if x.name == turnChoice.name][0]
        _safe_move(actor, turnChoice.moveCoord, map_obj)
        targets = [
            map_obj.arrayCenters[c] for c in turnChoice.targets
            if map_obj.arrayCenters.get(c, '') != ''
        ]
        if not targets and turnChoice.targets:
            # Fallback: coords may have shifted; resolve first one
            first_occupant = map_obj.arrayCenters.get(turnChoice.targets[0])
            if first_occupant and first_occupant != '':
                targets = [first_occupant]
        weaponAttack(actor, targets, weaponChoice, map_obj)

    elif turnChoice.type in ('Sdmg', 'cc'):
        castSpellTurn(actor, turnChoice, map_obj)

    elif turnChoice.type == 'heal':
        healSpellTurn(actor, turnChoice, map_obj)


def healSpellTurn(actor, turnChoice, map_obj):
    _safe_move(actor, turnChoice.moveCoord, map_obj)

    if not actor.alive or actor.health <= 0 or rules.incapacitated(actor) or tactics.counterspell(actor, map_obj):
        return
    peopleTargeted = _unique_actors_from_coords(turnChoice.targets, map_obj.arrayCenters)
    spell = actor.spells[turnChoice.name]

    if not actor.is_player:
        actor.spells[turnChoice.name][0] -= 1
        spell = actor.spells[turnChoice.name][1]
    else:
        actor.spellSlots[str(actor.spells[turnChoice.name]['lvl'])] -= 1

    dice = spell['dice']
    dmg = 0
    if dice[0] != '':
        for di in dice:
            if 'd' not in di:
                dmg = int(di)
                continue
            diceCount = int(re.findall(r'\d+', di)[0])
            diceDmg = int(re.findall(r'\d+', di)[1])
            dmg += sum(rollDice(diceCount, diceDmg, map_obj))

    if dmg > 0:
        for person in peopleTargeted:
            takeHealing(actor, person, dmg, map_obj)


def takeHealing(actor, people, dmg, map_obj):
    if rules.has_effect_rule(people, 'blockHealing') or lifecycle.aura(people, map_obj, 'suppress'):
        return
    dprint(actor.name, 'is healing', people.name, 'for', dmg)
    safe_log('\t' + actor.name + ' is healing ' + people.name + ' for ' + str(dmg), map_obj)
    if people.is_player:
        if any(x in people.status for x in ['deathSaves', 'unconscious']):
            people.health = 0
            people.status = []
            people.deathSaves = {'pass': [], 'fail': []}
    if dmg > 0:
        getattr(people, 'wounds', {}).clear()
    people.health = min(people.maxHealth, people.health + dmg)


def castSpellTurn(actor, turnChoice, map_obj):
    _safe_move(actor, turnChoice.moveCoord, map_obj)

    if not actor.alive or actor.health <= 0 or rules.incapacitated(actor) or tactics.counterspell(actor, map_obj):
        return
    peopleTargeted = _unique_actors_from_coords(turnChoice.targets, map_obj.arrayCenters)
    spell = actor.spells[turnChoice.name]

    if not actor.is_player:
        actor.spells[turnChoice.name][0] -= 1
        spell = actor.spells[turnChoice.name][1]
    else:
        actor.spellSlots[str(actor.spells[turnChoice.name]['lvl'])] -= 1

    # If this is a concentration spell, end any existing concentration first.
    is_concentration = str(spell.get('concentration', '')).strip().upper() == 'Y'
    if is_concentration:
        end_concentration(actor, map_obj)

    effect = spell.get('effect', '')
    if turnChoice.type == 'cc':
        peopleTargeted = [t for t in peopleTargeted if not rules.immune(t, effect)]
    peopleWhoPassedSave = []
    attacks = {}
    save = spell['save'].split()
    if spell['attack'] == '' and save:
        peopleHit = [x for x in peopleTargeted if rollSave(x, save[0], actor.spellDC, map_obj, magical=True)]
        peopleWhoPassedSave = [x for x in peopleTargeted if x not in peopleHit]
    else:
        peopleTargeted = [tactics.redirect(t, map_obj) for t in peopleTargeted]
        attacks = {x: tactics.attack(actor, x, map_obj, int(actor.spellAttackMod), False, rollDice)
                   for x in peopleTargeted}
        peopleHit = [x for x in peopleTargeted if attacks[x][0]]

    parts = rules.spell_parts(spell, map_obj)
    for person in peopleTargeted:
        if parts and (person in peopleHit or person in peopleWhoPassedSave):
            total = special.save_damage(person, parts, person in peopleHit, not spell['attack'], save[0] if save else '')
            if spell['attack']:
                total = tactics.defend(person, total, map_obj)
            takeDmg(actor, person, total, map_obj, kinds={k for v, k in parts if v},
                    critical=bool(spell['attack']) and attacks[person][1])

    if is_concentration and spell.get('area', '') != '':
        coords = map_obj._coord_list
        # Use area_coords (all hexes in the area) if the GUI set them;
        # fall back to targets only (AI path or legacy calls).
        zone_coords = list(getattr(turnChoice, 'area_coords', None) or turnChoice.targets)
        hex_indices = [coords.index(c) for c in zone_coords if c in coords]
        ps = create_persistent_spell(
            actor, turnChoice.name, spell,
            hex_indices=hex_indices,
            map_coords=zone_coords,
        )
        actor.concentration_spell = ps
        map_obj.persistent_spells.append(ps)
        safe_log(
            f'\t{actor.name} creates a {turnChoice.name} zone '
            f'({ps.rounds_remaining} rounds).',
            map_obj,
        )
        return

    if turnChoice.type == 'cc':
        for person in peopleHit:
            if effect:
                rules.apply_condition(person, effect, map_obj, actor,
                                      dict(save=save[0], dc=actor.spellDC, repeatSave=True, magical=True) if save else {})
            else:
                person.cc = [spell['lvl'], save, actor.spellDC]


def monster_weapon_average(weapon):
    return sum(v for v, _ in rules.weapon_parts(weapon, None, average=True))


def monster_weapon_damage(weapon, map_obj, critical=False):
    return sum(v for v, _ in rules.weapon_parts(weapon, map_obj, critical, roller=rollDice))


def weaponAttack(actor, targets, weap, map_obj, *, count=None, own_turn=True):
    """Execute weapon attacks against a list of targets.

    Each attack i uses targets[i % len(targets)] so you can pass one target
    (all attacks on same enemy) or multiple targets (one per attack).
    """
    if not targets:
        return

    if not actor.is_player:
        attacks = rules.sequence(actor, weap) if count is None else [weap] * count
        if not rules.available(actor, weap.name):
            return
        prof = 0
    else:
        attacks = [weap] * (actor.twoAttacks + 1 if count is None else count)
        prof = actor.proficiency

    spent = False
    for i, weap in enumerate(attacks):
        if not actor.alive or actor.health <= 0 or rules.incapacitated(actor):
            break
        target = targets[i % len(targets)]
        if not getattr(target, 'alive', 1) or getattr(actor, 'effectSources', {}).get('Charmed') is target:
            continue

        targDistance = actor_to_actor_distance(actor, target, map_obj)
        if targDistance > weap.range / 5:
            dprint(actor.name, 'out of range to hit', target.name, 'with', weap.name)
            safe_log(
                '\t' + actor.name + ' out of range to hit ' + target.name + ' with ' + weap.name
                + ' ... ' + str(targDistance) + ' .. ' + str(weap.range / 5), map_obj
            )
            continue

        if not spent:
            rules.spend(actor, attacks[0].name)
            spent = True
        target = tactics.redirect(target, map_obj)
        hit, is_crit, advantage = tactics.attack(
            actor, target, map_obj, int(weap.attackMod) + int(prof), weap.attackType == 'Melee', rollDice)
        if not hit:
            actor.leaped = False
            continue
        hit_val = 2 if is_crit else 1
        if not actor.is_player:
            special.weapon_hit(actor, target, weap, map_obj, is_crit, own_turn=own_turn,
                               advantage=advantage)
        else:
            sides = int(re.findall(r'\d+', weap.diceType)[0])
            dmg = sum(rollDice(int(weap.diceCount) * hit_val, sides, map_obj)) + int(weap.dmgMod)
            dmg += actor.classMeleeDmg([hit_val], 0)
            takeDmg(actor, target, dmg, map_obj, weapon_type(weap), weapon=weap, attack=True, critical=is_crit)
        retaliation = lifecycle.config(target).get('contact')
        if retaliation and weap.attackType == 'Melee' and actor.alive:
            parts = retaliation * target.mergedCount
            lifecycle.pulse(target, actor, map_obj, dict(damage=parts))


def weapon_type(weap):
    types = getattr(weap, 'damageTypes', ())
    return types[0] if types else ''


def takeDmg(actor, target, dmg, map_obj, damage_type='', *, weapon=None, attack=False, kinds=(), critical=False):
    if damage_type:
        dmg = rules.adjusted(target, [(dmg, damage_type)], weapon=weapon)[damage_type]
    if dmg > 0 and getattr(target, 'effectSources', {}).get('Cursed') is actor:
        dmg += rules.adjusted(target, [(rollDice(1, 6, map_obj)[0], 'Necrotic')])['Necrotic']
    if attack:
        dmg = tactics.defend(target, dmg, map_obj)
    if getattr(target, 'altitude', 0) or (battlefield.covered(target) and actor is not target.effectSources['Stunned']):
        return
    kinds = {damage_type} if damage_type else kinds
    dmg = lifecycle.absorb(target, dmg, map_obj, kinds)
    absorbed = min(getattr(target, 'tempHP', 0), max(0, dmg))
    if absorbed:
        target.tempHP -= absorbed
        dmg -= absorbed
    if dmg <= 0:
        return
    dprint(actor.name, 'is doing', dmg, 'to', target.name)
    safe_log('\t' + actor.name + ' is doing ' + str(dmg) + ' to ' + target.name, map_obj)

    if not target.is_player:
        target.health -= dmg
        if target.health <= 0:
            lifecycle.zero(target, map_obj, dmg, kinds, critical)
    else:
        if 'deathSaves' in target.status:
            target.deathSaves['fail'].append(1)
            safe_log('\t\tActor: ' + target.name + ' is in deathSaves', map_obj)
            printDeathSaves(target.deathSaves, map_obj)
            if sum(target.deathSaves['fail']) >= 3:
                target.alive = 0
        else:
            target.health -= dmg
            if target.health <= 0:
                if 'deathSaves' not in target.status:
                    target.status.append('deathSaves')
                    target.cc = []

    if not target.alive and not getattr(target, 'deathHandled', False):
        lifecycle.die(target, map_obj)
    if target.health <= 0:
        rules.release_grapples(map_obj)
        rules.expire_source_effects(target, map_obj, 'start')
        rules.expire_source_effects(target, map_obj, 'end')
    # Accumulate damage dealt for player actors (damage tracker).
    if dmg > 0 and getattr(actor, 'is_player', False):
        actor._damage_dealt = getattr(actor, '_damage_dealt', 0) + dmg

    # Only trigger a concentration save if the target actually took damage.
    if dmg > 0:
        concentration_save(target, int(dmg), map_obj)



def takeReaction(actor, map_obj, target):
    if not tactics.can_react(actor):
        return
    actor.reaction = 0
    if not tactics.strike(actor, target, map_obj, melee=True):
        actor.reaction = 1
