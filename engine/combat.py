"""
Combat resolution: turn AI, weapon attacks, spell casting, damage, reactions.
No Qt imports — fully testable.
"""
import re
from dataclasses import dataclass
from typing import Optional

from engine import companions, features, forms, martial, hero_classes, enfeeblement
from engine.utils import safe_log, dprint
from engine.dice import rollDice, rollSave, rollDeathSave, printDeathSaves
from engine.targeting import (
    drawLine, coordWithinReach, moveWithingReach,
    bestSphere, bestLine2, bestSquare, bestCone, calcMoveHexes,
    _bfs_path_dest, _bfs_cost_from,
)
from engine.persistent import (
    create_persistent_spell, end_concentration, concentration_save, apply_zone_to_actor,
)
from engine.size_utils import (
    get_actor_anchor_index, actor_min_distance, nearest_footprint_index,
    dedup_actor_list, get_actor_footprint_coords, get_size_cat, can_place_footprint,
    actor_to_actor_distance, compute_footprint, get_actor_anchor,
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
    if dest_coord is None:
        return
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
    from engine import death_knight
    death_knight.sync(map_obj, sortedInitList)
    totalList = map_obj.party + map_obj.enemy
    companions.dismiss_orphans(totalList)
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
        del sortedInitList[deadActor]
    return deadActors


def reset_actor(actor):
    """Fresh encounter only. Restored or prepared encounters keep their snapshot."""
    forms.restore_sheet(actor)
    actor.health = actor.maxHealth
    actor.defineSpellSlots()
    actor.deathSaves = {'pass': [], 'fail': []}
    actor.alive = 1
    actor.status = []
    actor.legRes = actor.maxLegRes
    actor.legActions = actor.maxLegActions
    actor.cc = []
    actor.restrained = []
    actor.concentration_spell = None
    actor.active_conditions = set()
    actor.maxSpeed = getattr(actor, "maxSpeed", actor.speed)
    actor.speed = actor.maxSpeed
    actor.hasAction = actor.hasBonusAction = True
    actor.reaction = 1
    actor._damage_dealt = 0
    actor.savage_turn = actor.cleave_turn = None
    actor.temp_hp = 0
    actor.sneak_turn = actor.colossus_turn = None
    actor.fancy_footwork = set()
    features.reset(actor)
    actor.health = actor.maxHealth


def begin_turn(actor, map_obj):
    """Refresh costs and process ongoing effects identically in both modes."""
    actor.hasAction = actor.hasBonusAction = True
    actor.reaction = 1
    actor._ranger_used = False
    actor._slot_spent = False
    actor.speed = getattr(actor, "maxSpeed", actor.speed)
    map_obj.turn_serial = getattr(map_obj, "turn_serial", 0) + 1
    actor.fancy_footwork = set()
    actor._taking_turn = True
    actor._commanded = False
    features.begin(actor, map_obj)
    if getattr(actor, "groveling", False):
        return False
    prone = features.effect(actor, "Prone")
    if prone and actor.speed > 0 and not getattr(actor, "restrained", None):
        cost = 5 if features.level(actor, "monk.brewmaster") >= 6 else actor.speed // 2
        actor.speed = max(0, actor.speed - cost)
        actor.effects.remove(prone)
    if not actor.alive:
        return False
    for zone in list(getattr(map_obj, "persistent_spells", [])):
        apply_zone_to_actor(zone, actor, map_obj)
        if not actor.alive:
            return False
    if actor.cc and not (features.effect(actor,'Tremor Totem') and
                         getattr(actor,'cc_condition','') in ('Charmed','Frightened')):
        if actor.legRes:
            actor.legRes -= 1
            actor.cc = []
        else:
            from_zone = len(actor.cc) > 3 and actor.cc[3]
            if from_zone or not rollSave(actor, actor.cc[1][0], actor.cc[2], map_obj,
                                         condition=getattr(actor,"cc_condition",None)):
                actor.cc = []
            return False
    return True


def finish_turn(actor, map_obj):
    features.end(actor, map_obj)
    actor.fancy_footwork = set()
    actor._taking_turn = False
    actor.speed = getattr(actor, "maxSpeed", actor.speed)
    actor._slot_spent = False
    actor._ranger_used = False


def takeTurn(actor, map_obj, interactive=False, gViewer=None):
    """
    AI turn decision function.
    Loops through every weapon and spell, decides best move/cast to maximise damage/healing.
    Returns [actor, map_obj, turnChoices, turnChoice] in interactive mode, else executes action.
    """
    if getattr(actor, "owner", None):
        return
    dprint(gViewer)
    if not interactive and not getattr(actor, "_taking_turn", False):
        # Public standalone callers may invoke takeTurn repeatedly.
        actor.hasAction = actor.hasBonusAction = True
        actor._ranger_used = actor._slot_spent = False

    if not actor.is_player:
        actor.legActions = actor.maxLegActions
    else:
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

    choices, best = available_actions(actor, map_obj)
    if interactive:
        map_obj.graphicsViewer.setCurMoveCoords(calcMoveHexes(actor, map_obj))
        # Legacy mid-turn sessions may already have spent every action.
        return [actor, map_obj, choices, best or myAction("dash", "dash", 0, 0, None, None, [])]

    # Re-evaluate after the first action. Never repeat the same budget.
    for _ in range(2):
        if best is None:
            break
        before = get_actor_anchor_index(actor, map_obj)
        if not doAction(actor, map_obj, best):
            break
        if not actor.alive or actor.health <= 0 or not (actor.hasAction or actor.hasBonusAction):
            break
        if not any(a.alive for a in map_obj.enemy) or not any(a.alive for a in map_obj.party):
            break
        if not actor.hasAction and not any(c.action_type == "bonus_action" for c in choices) and not getattr(actor, "builds", {}):
            break
        after = get_actor_anchor_index(actor, map_obj)
        if before != after and before is not None and after is not None:
            spent = map_obj.movement_cost(actor, before, after)
            actor.speed = max(0, actor.speed - 5 * spent)
        choices, best = available_actions(actor, map_obj)


def available_actions(actor, map_obj):
    """Return choices and an optional recommendation without advancing the turn."""
    healDownedTeammate = [coord for coord, mate in map_obj.arrayCenters.items()
                          if mate in map_obj.party and "deathSaves" in getattr(mate, "status", ())]
    if not map_obj.party or not map_obj.enemy:
        return [], None
    # --- Restrained: speed is 0 this turn ---
    is_restrained = bool(getattr(actor, 'restrained', []))
    effective_speed = 0 if is_restrained else actor.speed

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

    myIndex = get_actor_anchor_index(actor, map_obj)
    if myIndex is None:
        myIndex = [
            map_obj._coord_idx[i]
            for i in map_obj.arrayCenters.keys()
            if map_obj.arrayCenters[i] is actor
        ][0]
    closest = 999
    distance = []
    enemyList = [i for i in enemyList if map_obj.arrayCenters[map_obj._coord_list[i]].alive]
    for index in enemyList:
        dist = actor_to_actor_distance(actor, map_obj.arrayCenters[map_obj._coord_list[index]], map_obj)
        distance.append(dist)
        if dist <= closest:
            closest = dist
            toAttack = map_obj.arrayCenters[map_obj._coord_list[index]]

    if not distance:
        return [], None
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

    # Wall-aware BFS cost from the closest target.  Used to rank move candidates
    # by true path distance to the target rather than straight-line distance.
    _target_bfs_cost = _bfs_cost_from(closestIndex, map_obj)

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
        if dest_idx is not None and _dest_valid(dest_idx):
            return _coords[dest_idx]
        # BFS dest is None or occupied — use wall-aware BFS cost to rank candidates
        bfs_cost = (_target_bfs_cost if target_index == closestIndex
                    else _bfs_cost_from(target_index, map_obj))
        if moveMatrix:
            return _coords[min(moveMatrix, key=lambda idx: bfs_cost.get(idx, 99999))]
        return myCoord

    turnChoices = []
    myCoord = map_obj._coord_list[myIndex]
    # A large actor can reach a target from an edge of its footprint. Ranking
    # just the nominal anchors can trap two adjacent large creatures forever.
    large_dest = None
    if _actor_multi_hex and moveMatrix and minDist > 1:
        enemy_hexes = [map_obj._coord_idx[c] for c in get_actor_footprint_coords(closestGuy, map_obj)]
        large_dest = min((min(map_obj.distanceCalc(map_obj._coord_idx[c], e)
                              for c in compute_footprint(_coords[i], _actor_size_cat, map_obj)
                              for e in enemy_hexes), map_obj.distanceCalc(myIndex, i), i)
                         for i in moveMatrix)


    # --- Weapon choices ---
    for weap in actor.weaponList:
        avgDmg = 0
        if int(minDist) > int((int(weap.range) + int(effective_speed)) / 5):
            turnChoices.append(myAction(
                name=weap.name, type='Wdmg', mod=0, numHit=0,
                currCoord=map_obj._coord_list[myIndex],
                moveCoord=map_obj._coord_list[myIndex], targets=[]
            ))
            continue

        anyOpenSpot = [x for x in distanceMatrix if x[1] <= int(weap.range) / 5]
        if (len(anyOpenSpot) == 0 and minDist > int(weap.range) / 5
                and not (large_dest and large_dest[0] <= int(weap.range) / 5)):
            # No reachable hex is within weapon range this turn — advance as
            # close as possible toward the target instead of standing still.
            newCoord = _best_dest(closestIndex, int(weap.range) / 5)
            turnChoices.append(myAction(
                name=weap.name, type='Wdmg', mod=0, numHit=0,
                currCoord=map_obj._coord_list[myIndex],
                moveCoord=newCoord, targets=[]
            ))
            continue

        newCoord = (myCoord if minDist <= int(weap.range) / 5 else
                    _coords[large_dest[2]] if large_dest and large_dest[0] <= int(weap.range) / 5
                    else _best_dest(closestIndex, int(weap.range) / 5))

        if not actor.is_player:
            sequence = monster_sequence(actor, weap)
            avgDmg = sum(monster_weapon_average(w) for w in sequence)
        else:
            attackTimes = 1 + actor.twoAttacks
            if isinstance(weap.diceType, list):
                dice = int(re.findall(r'\d+', weap.diceType[0])[0]) if weap.diceType else 0
            else:
                dice = int(re.findall(r'\d+', weap.diceType)[0])
            diceCount = weap.diceCount
            avgDmg += attackTimes * (weap.dmgMod + diceCount * (dice + 1) / 2)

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

    can_cast = not (getattr(actor, "active_form", None) or features.effect(actor, "Rage"))
    for spell in actor.spells if can_cast else ():
        if not actor.is_player:
            if actor.spells[spell][1]['combat'] == 'n' or actor.spells[spell][0] <= 0:
                continue
            myArea = actor.spells[spell][1]['area']
            myEffect = actor.spells[spell][1]['effect']
            myDice = actor.spells[spell][1]['dice']
            myRange = actor.spells[spell][1]['range']
            _spell_atype = 'action'
        else:
            if features.level(actor, "death_knight") and spell in ("Command", "Ray of Enfeeblement"):
                continue
            _spell_time = actor.spells[spell].get('time', '1 Action')
            if (actor.spells[spell].get('combat', 'n') == 'n'
                    or not features.slot_for(actor,actor.spells[spell])
                    or (actor.spells[spell]['lvl'] and getattr(actor, '_slot_spent', False))
                    or _spell_time not in ("1 Action", "1 Bonus Action")):
                continue
            myArea = actor.spells[spell]['area']
            myEffect = actor.spells[spell]['effect']
            myDice = actor.spells[spell]['dice']
            myRange = actor.spells[spell]['range']
            _spell_atype = 'bonus_action' if _spell_time == '1 Bonus Action' else 'action'

        avgDmg = 0

        if (actor.is_player and getattr(actor,'builds',{}) and spell in
                ('Demon Spikes','Metamorphosis','Fel Rush','Consecration','Combustion',
                 'Breath of Eons','Dream Flight','Apotheosis')):
            if not any(e.name.startswith(spell) for e in getattr(actor,'effects',[])):
                turnChoices.append(myAction(spell,'heal',13,1,myCoord,myCoord,[myCoord],
                                            action_type=_spell_atype))
            continue
        if (actor.is_player and getattr(actor,'builds',{}) and
                spell in ('Aid','Bless','Shield of Faith','Prayer of Mending')):
            if getattr(getattr(actor,'concentration_spell',None),'spell_name',None)==spell:
                continue
            eligible = [t for t in features.allies(actor,map_obj)
                        if t.alive and not features.effect(t,spell)
                        and features.nearby(actor,t,map_obj,_parse_range_ft(myRange))]
            if eligible:
                chosen = min(eligible,key=lambda t:t.health/t.maxHealth)
                value = min(3,len(eligible))*5 if spell in ('Aid','Bless') else 6
                turnChoices.append(myAction(spell,'heal',value,1,myCoord,myCoord,
                                           [get_actor_anchor(chosen,map_obj)],action_type=_spell_atype))
            continue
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
                    if x[0] <= actor.speed / 5 and x[1] <= spellRange
                ]
                # Also allow casting if an ally is already within range from current position
                allyInRange = any(
                    map_obj.distanceCalc(myIndex, i) <= spellRange + actor.speed / 5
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
                avgDmg = _spell_average(myDice)

                hexLimit = spellRange + actor.speed / 5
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

        if "sphere" in myArea and not _parse_range_ft(myRange):
            radius = _parse_range_ft(myArea) / 5
            cells = [coord for i, coord in enumerate(_coords)
                     if map_obj.distanceCalc(myIndex, i) <= radius]
            hits = [_coords[i] for i in enemyList if _coords[i] in cells]
            if spell == "Holy Nova":
                hits += [_coords[i] for i in partyList if _coords[i] in cells]
            if myEffect == "Healing":
                hits = [_coords[i] for i in partyList if _coords[i] in cells]
            kind = "heal" if myEffect == "Healing" else "cc" if myEffect in conditionsList else "Sdmg"
            value = 10 if kind == "cc" or spell == "Ebon Might" else _spell_average(myDice)
            turnChoices.append(myAction(spell, kind, len(hits) * value, len(hits),
                                        myCoord, myCoord, hits, myCoord, cells, _spell_atype))
            continue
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
                avgDmg = _spell_average(myDice)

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
            hexLimit = (_parse_range_ft(myRange) / 5) + actor.speed / 5
            distance_hits = [index for index in enemyList if map_obj.distanceCalc(myIndex, index) <= hexLimit]
            anyOpenSpot = [
                x for x in distanceMatrix
                if x[0] <= actor.speed / 5 and x[1] <= _parse_range_ft(myRange) / 5
            ]
            if len(anyOpenSpot) == 0 and minDist > _parse_range_ft(myRange) / 5:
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
                avgDmg = _spell_average(myDice)

                reachLimit = _parse_range_ft(myRange) / 5
                if reachLimit >= actor.optRange:
                    moveToCoord = coordWithinReach(myCoord, closestCoord, actor.optRange, map_obj)
                    if map_obj.distanceCalc(
                        map_obj._coord_idx[moveToCoord],
                        map_obj._coord_idx[myCoord]
                    ) > actor.speed / 5:
                        moveToCoord = coordWithinReach(myCoord, closestCoord, reachLimit, map_obj)
                else:
                    moveToCoord = coordWithinReach(myCoord, closestCoord, reachLimit, map_obj)

                targets = [closestCoord]
                if spell == "Azure Strike":
                    second = next((i for i in enemyList if _coords[i] != closestCoord
                                   and map_obj.distanceCalc(i, closestIndex) <= 6
                                   and map_obj.distanceCalc(i, map_obj._coord_idx[moveToCoord]) <= reachLimit), None)
                    if second is not None:
                        targets.append(_coords[second])
                if spell == "Living Flame" and healDownedTeammate:
                    nearby = [c for c in healDownedTeammate
                              if map_obj.distanceCalc(myIndex, map_obj._coord_idx[c]) <= reachLimit]
                    if nearby:
                        targets, moveToCoord, avgDmg = nearby[:1], myCoord, 100
                turnChoices.append(myAction(
                    name=spell, type='Sdmg', mod=avgDmg * len(targets), numHit=len(targets),
                    currCoord=map_obj._coord_list[myIndex],
                    moveCoord=moveToCoord, targets=targets,
                    action_type=_spell_atype
                ))
            elif myEffect in conditionsList or spell == "Death Grip":
                reachLimit = _parse_range_ft(myRange) / 5
                if reachLimit >= actor.optRange:
                    moveToCoord = coordWithinReach(myCoord, closestCoord, actor.optRange, map_obj)
                    if map_obj.distanceCalc(
                        map_obj._coord_idx[moveToCoord],
                        map_obj._coord_idx[myCoord]
                    ) > actor.speed / 5:
                        moveToCoord = coordWithinReach(myCoord, closestCoord, reachLimit, map_obj)
                else:
                    moveToCoord = coordWithinReach(myCoord, closestCoord, reachLimit, map_obj)

                turnChoices.append(myAction(
                    name=spell, type='cc', mod=1, numHit=1,
                    currCoord=map_obj._coord_list[myIndex],
                    moveCoord=moveToCoord, targets=[closestCoord],
                    action_type=_spell_atype
                ))

    # --- Break Free (Restrained) ---
    # If the actor is Restrained they can spend their action trying to escape.
    # The AI will choose this if they can't meaningfully act from their current position
    # (best current action mod == 0) OR if breaking free is estimated to be more valuable.
    if is_restrained:
        save_type, break_dc = actor.restrained[0], actor.restrained[1]
        # Estimate average weapon damage the actor could deal if free (with full movement).
        best_current = max((float(c.mod) for c in turnChoices), default=0)
        avg_weapon_dmg = 0
        for weap in actor.weaponList:
            value = (weap.diceCount*(int(weap.diceType.lstrip('d'))+1)/2+weap.dmgMod
                     if actor.is_player else monster_weapon_average(weap))
            avg_weapon_dmg = max(avg_weapon_dmg,value)
        if not actor.is_player:
            attacks = actor.multiAttack.get(actor.weaponList[0].name, 1) if actor.weaponList else 1
            avg_weapon_dmg *= attacks
        # Rough break-free value: expected damage if freed (discounted by ~50% chance to fail save)
        break_free_mod = avg_weapon_dmg * 0.6 if avg_weapon_dmg > 0 else 0.5
        # Only add if meaningful OR if no current options
        if best_current == 0 or break_free_mod > best_current * 0.8:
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
    turnChoices.extend(features.choices(actor, map_obj))
    turnChoices.extend(companions.choices(actor, map_obj))
    if features.level(actor, "evoker"):
        turnChoices.extend(features.evoker.variants(actor, turnChoices, map_obj))
    turnChoices = [c for c in turnChoices if getattr(actor, _budget(c), True)]
    turnChoice = features.recommend(actor,turnChoices,map_obj)

    # Override: prioritise healing a downed teammate
    if len(healDownedTeammate) != 0:
        mostHealing = 0
        for choice in turnChoices:
            if (choice.type == 'heal' and choice.name not in ('Bless','Shield of Faith','Prayer of Mending')
                    and float(choice.mod) >= float(mostHealing)
                    and float(choice.mod) != 0
                    and any(x in healDownedTeammate for x in choice.targets)):
                dprint('Prioritizing healing downed teammate!')
                mostHealing = choice.mod
                turnChoice = choice

    return turnChoices, turnChoice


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
    save_type, dc = actor.restrained[0], actor.restrained[1]
    safe_log(f'\t{actor.name} attempts to break free! ({save_type} DC {dc})', map_obj)
    failed = rollSave(actor, save_type, dc, map_obj)
    if not failed:
        actor.restrained = []
        snare = features.effect(actor,"Ensnaring Strike")
        if snare:
            end_concentration(snare.source,map_obj)
        safe_log(f'\t{actor.name} breaks free from Restrained!', map_obj)
    else:
        safe_log(f'\t{actor.name} fails to break free and remains Restrained.', map_obj)


def _budget(choice):
    return "hasBonusAction" if getattr(choice, "action_type", "action") == "bonus_action" else "hasAction"


def doAction(actor, map_obj, turnChoice):
    """Resolve a validated action once. Invalid input keeps its action budget."""
    if not turnChoice or not actor.alive or actor.health <= 0:
        return False
    budget = _budget(turnChoice)
    if not getattr(actor, budget, True):
        return False
    kind = turnChoice.type
    if kind != "Wdmg" and features.level(actor, "evoker") and features.evoker.variant(turnChoice.name):
        if not features.evoker.cast_variant(actor, map_obj, turnChoice):
            return False
    elif kind == "feature":
        execute = companions.execute if turnChoice.name in companions.COMMANDS else features.execute
        if not execute(actor, map_obj, turnChoice):
            return False
    elif kind == "dash":
        if turnChoice.moveCoord not in map_obj.arrayCenters:
            return False
        map_obj.dashActor(actor, turnChoice.moveCoord)
    elif kind == "break_free":
        if not getattr(actor, "restrained", []):
            return False
        _doBreakFree(actor, map_obj, turnChoice)
    elif kind == "Wdmg":
        weapon = next((w for w in actor.weaponList if w.name == turnChoice.name), None)
        targets = [map_obj.arrayCenters.get(c) for c in turnChoice.targets]
        if (not weapon or not targets or any(not t or not t.alive for t in targets)
                or budget != "hasAction"):
            return False
        _safe_move(actor, turnChoice.moveCoord, map_obj)
        if not actor.alive or actor.health <= 0 or any(
                actor_to_actor_distance(actor, t, map_obj) > weapon.range / 5 for t in targets):
            return False
        weaponAttack(actor, targets, weapon, map_obj)
    elif kind in ("Sdmg", "cc", "heal"):
        if getattr(actor, "active_form", None) or features.effect(actor, "Rage"):
            return False
        if turnChoice.name not in actor.spells:
            return False
        if actor.is_player:
            bonus = actor.spells[turnChoice.name].get("time") == "1 Bonus Action"
            if bonus != (budget == "hasBonusAction"):
                return False
        cast = healSpellTurn if kind == "heal" else castSpellTurn
        if not cast(actor, turnChoice, map_obj):
            return False
    else:
        return False
    setattr(actor, budget, False)
    safe_log("Action: " + turnChoice.name, map_obj)
    return True


def spend_spell(actor, name):
    """Return the spell only if its use was paid for. Level zero is unlimited."""
    entry = actor.spells[name]
    if not actor.is_player:
        if entry[0] <= 0:
            return None
        entry[0] -= 1
        return entry[1]
    level = str(entry["lvl"])
    if level != "0":
        pool = features.slot_for(actor,entry)
        if pool is None or getattr(actor, "_slot_spent", False):
            return None
        if pool=='Pact Magic':
            features.spend(actor,pool)
            entry = dict(entry,lvl=actor.pact_level,pact_spent=True)
        else:
            actor.spellSlots[pool] -= 1
        actor._slot_spent = True
    from model.warcraft_spells import empower
    return empower(actor,name,entry)


def _spell_average(dice):
    result = 0
    for term in dice:
        if not term:
            continue
        if "d" not in term:
            result += int(term)
        else:
            count, sides = map(int, re.findall(r"[0-9]+", term)[:2])
            result += count * (sides + 1) / 2
    return result


def _roll_spell(spell, grid, critical=False):
    result = 0
    for term in spell.get("dice", []):
        if not term:
            continue
        if "d" not in term:
            result += int(term)
            continue
        count, sides = map(int, re.findall(r"[0-9]+", term)[:2])
        if count and sides:
            result += sum(rollDice(count * (2 if critical else 1), sides, grid))
    return result


def _interrupted(caster, grid, name, spell):
    """A failed 2024 Counterspell save costs the action but not the caster's slot."""
    if not hasattr(grid,'party') or int(spell['lvl'])<1:
        return False
    for defender in grid.enemy if caster in grid.party else grid.party:
        if not getattr(defender,'builds',None) or not defender.reaction:
            continue
        fragments = (features.level(defender,'demon_hunter')>=11
                     and defender.resources.get('Soul Fragments',0)>=2)
        counter = defender.spells.get('Counterspell')
        if not fragments and not (counter and features.slot_for(defender,counter)):
            continue
        if not features.nearby(caster,defender,grid,60):
            continue
        if getattr(grid,'walls',None) and any(c in grid.walls for c in drawLine(
                get_actor_anchor(defender,grid),get_actor_anchor(caster,grid),grid)):
            continue
        if not features.reaction_allowed(defender,grid,'Counterspell against '+name):
            continue
        if fragments:
            features.spend(defender,'Soul Fragments',2)
            dc = 8+defender.proficiency+features.stat(defender,'Wisdom')
        else:
            slot = features.slot_for(defender,counter)
            if slot=='Pact Magic':
                features.spend(defender,slot)
            else:
                defender.spellSlots[slot] -= 1
            dc = counter['dc']
        defender.reaction = 0
        if rollSave(caster,'Constitution',dc,grid):
            if caster.is_player:
                if spell.get('pact_spent'):
                    caster.resources['Pact Magic'] += 1
                else:
                    caster.spellSlots[str(spell['lvl'])] += 1
                caster._slot_spent = False
            safe_log(f"{defender.name} interrupts {caster.name}'s {name}.",grid)
            return True
    return False


def healSpellTurn(actor, turnChoice, map_obj):
    peopleTargeted = _unique_actors_from_coords(turnChoice.targets, map_obj.arrayCenters)
    if (turnChoice.name in ('Aid','Bless','Shield of Faith','Prayer of Mending') and
            any(t not in features.allies(actor,map_obj) for t in peopleTargeted)):
        return False
    if not peopleTargeted:
        return False
    spell = spend_spell(actor, turnChoice.name)
    if spell is None:
        return False
    _safe_move(actor, turnChoice.moveCoord, map_obj)
    if _interrupted(actor,map_obj,turnChoice.name,spell):
        return True
    from model.warcraft_spells import resolve_spell
    if resolve_spell(actor, map_obj, turnChoice, spell, peopleTargeted):
        return True
    amount = _roll_spell(spell, map_obj)
    for person in peopleTargeted:
        takeHealing(actor, person, amount, map_obj, spell=True)
    features.on_cast(actor, map_obj, turnChoice.name, int(spell["lvl"]), [])
    return True


def takeHealing(actor, people, dmg, map_obj, *, spell=False):
    if dmg <= 0 or not people.alive or features.effect(people, "Mortal Strike"):
        return 0
    if features.effect(people, "Vampiric Blood"):
        dmg += sum(rollDice(1, 6, map_obj))
    if people.is_player and any(x in people.status for x in ("deathSaves", "unconscious")):
        people.health = 0
        people.status = [x for x in people.status if x not in ("deathSaves", "unconscious")]
        people.deathSaves = {"pass": [], "fail": []}
    actual = max(0, min(people.maxHealth - people.health, dmg))
    people.health += actual
    safe_log(f"{actor.name} is healing {people.name} for {actual}", map_obj)
    if actual:
        features.on_heal(actor, people, map_obj, actual, spell=spell)
    return actual


def attack_roll(actor, grid, *, advantage=False, disadvantage=False):
    disadvantage = enfeeblement.next_attack(actor) or disadvantage
    prayer = features.effect(actor,'Guided Prayer')
    if prayer:
        advantage = True
        actor.effects.remove(prayer)
    disadvantage = bool(disadvantage or features.effect(actor,'Freezing Trap') or
                        features.effect(actor, "Poisoned") or getattr(actor, "disadvantage", False))
    if disadvantage == bool(advantage):
        return rollDice(1, 20, grid)[0]
    return (min if disadvantage else max)(rollDice(2, 20, grid))


def _attack_hits(target, natural, modifier, grid):
    """Use Shield only when it can actually turn a hit into a miss."""
    if natural == 1:
        return False
    total = natural + modifier
    shield = features.effect(target, "Shield")
    ac = target.ac - (2 if features.effect(target, "Shattering Star") else 0)
    ac += 2 if features.effect(target,'Shield of Faith') else 0
    ac += 2 if features.effect(target,'Demon Spikes') else 0
    ac += features.evoker.ac_bonus(target)
    ac += int(bool(features.campaign_magic.bonded(target, grid)))
    ac += 2 if features.effect(target,'Metamorphosis: Vengeance') else 0
    ac += 5 if shield else 0
    if natural!=20 and (total < ac or features.warding(target, grid, total)):
        return False
    if (natural!=20 and not shield and total < ac + 5 and target.is_player and target.reaction
            and target.health > 0 and "Shield" in target.spells
            and target.spellSlots.get("1", 0) > 0 and not getattr(target, "_slot_spent", False)
            and features.reaction_allowed(target,grid,"Shield (one 1st-level slot)")):
        target.spellSlots["1"] -= 1
        if getattr(target, "_taking_turn", False):
            target._slot_spent = True
        target.reaction = 0
        features.apply(target, "Shield", target, 1, "start")
        safe_log(f"{target.name} casts Shield (+5 AC).", grid)
        features.on_cast(target, grid, "Shield", 1, [])
        return False
    if (getattr(target,'resources',{}).get('Dispersion') and target.health*2<=target.maxHealth
            and features.reaction_allowed(target,grid,'Dispersion')
            and features.spend(target,'Dispersion')):
        target.reaction = 0
        target.hasAction = target.hasBonusAction = False
        features.apply(target,'Dispersion',target,2 if getattr(target,'_taking_turn',False) else 1)
    return True


def _can_crit(target):
    return "Critical Hits" not in getattr(target, "sheet_traits", {}).get("immunities", ())


def castSpellTurn(actor, turnChoice, map_obj):
    peopleTargeted = _unique_actors_from_coords(turnChoice.targets, map_obj.arrayCenters)
    if turnChoice.name in ("Flurry","Scorching Ray") and getattr(actor,'builds',{}):
        peopleTargeted = [map_obj.arrayCenters[c] for c in turnChoice.targets if map_obj.arrayCenters.get(c)]
    if not peopleTargeted and not getattr(turnChoice, "area_coords", None):
        return False
    spell = spend_spell(actor, turnChoice.name)
    if spell is None:
        return False
    _safe_move(actor, turnChoice.moveCoord, map_obj)
    if _interrupted(actor,map_obj,turnChoice.name,spell):
        return True
    innate = spell.get("source") == "Sorcerer" and features.effect(actor, "Innate Sorcery")
    innate = innate or forms.tree_spell(actor,spell)
    dc = int(spell.get("dc", actor.spellDC)) + int(bool(innate))
    from model.warcraft_spells import resolve_spell
    if features.evoker.resolve_special(actor, map_obj, turnChoice, dict(spell, dc=dc), peopleTargeted):
        return True
    if resolve_spell(actor, map_obj, turnChoice, dict(spell, dc=dc), peopleTargeted):
        return True
    # If this is a concentration spell, end any existing concentration first.
    is_concentration = str(spell.get('concentration', '')).strip().upper() == 'Y'
    if is_concentration:
        end_concentration(actor, map_obj)

    save = spell["save"].split()
    critical = False
    if spell["attack"]:
        natural = attack_roll(actor, map_obj, advantage=bool(innate or features.effect(actor,'Combustion')
                              or any(features.effect(t,'Freezing Trap') or features.effect(t,'Shining Smite')
                                     or getattr(t,"restrained",None) for t in peopleTargeted)),
                              disadvantage=any(hero_classes.disadvantage(actor,t) for t in peopleTargeted))
        modifier = int(spell.get("attack_mod", actor.spellAttackMod))
        if features.effect(actor,'Bless'):
            modifier += sum(rollDice(1,4,map_obj))
        peopleHit = [x for x in peopleTargeted if _attack_hits(x, natural, modifier, map_obj)]
        critical = natural == 20 and len(peopleHit) == 1 and _can_crit(peopleHit[0])
    elif save:
        peopleHit = [x for x in peopleTargeted if rollSave(x, save[0], dc, map_obj,
                     **({"condition": spell["effect"]} if spell["effect"] in ("Charmed","Frightened") else {}))]
    else:
        peopleHit = peopleTargeted
    dmg = _roll_spell(spell, map_obj, critical)
    if is_concentration and spell.get('area', '') != '':
        coords = map_obj._coord_list
        # Use area_coords (all hexes in the area) if the GUI set them;
        # fall back to targets only (AI path or legacy calls).
        zone_coords = list(getattr(turnChoice, "area_coords", None) or turnChoice.targets)
        if (not getattr(turnChoice, "area_coords", None) and "sphere" in spell["area"]
                and turnChoice.castCoord in map_obj._coord_idx):
            center = map_obj._coord_idx[turnChoice.castCoord]
            radius = _parse_range_ft(spell["area"]) / 5
            zone_coords = [c for i, c in enumerate(coords) if map_obj.distanceCalc(i, center) <= radius]
        hex_indices = [coords.index(c) for c in zone_coords if c in coords]
        ps = create_persistent_spell(
            actor, turnChoice.name, dict(spell, dc=dc),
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

    damaged = []
    if (spell.get('effect') in ('Psychic','Necrotic') and spell.get('lvl') and peopleHit
            and features.effect(actor,'Shadowform')):
        extra_shadow = sum(rollDice(1,6,map_obj))
        dmg += extra_shadow
        if features.level(actor,'priest.shadow')>=17:
            recipients = [u for u in features.allies(actor,map_obj) if features.nearby(actor,u,map_obj,30)]
            takeHealing(actor,max(recipients,key=lambda u:u.maxHealth-u.health),extra_shadow,map_obj)
    for person in peopleTargeted:
        amount = dmg if person in peopleHit else dmg // 2 if save else 0
        extra = []
        if spell["attack"] and person in peopleHit and features.effect(person, "Death and Decay", actor):
            extra.append((sum(rollDice(2 if critical else 1, 6, map_obj)), "Necrotic"))
        if spell["attack"] and person in peopleHit and features.effect(actor, "Ebon Might"):
            extra.append((sum(rollDice(2 if critical else 1, 4, map_obj)), "Force"))
        if (amount or extra) and takeDmg(actor, person, amount, map_obj, spell["effect"], extras=extra,
                                         attack=bool(spell['attack'])):
            damaged.append(person)
    if turnChoice.type == "cc" and save and not (is_concentration and spell.get("area")):
        for person in peopleHit:
            if spell['effect'] in ('Charmed','Frightened') and features.effect(person,'Tremor Totem'):
                continue
            if spell['effect'] in ('Paralyzed','Restrained') and features.effect(person,'Tree of Life'):
                continue
            if spell["effect"] in getattr(person,"sheet_traits",{}).get("condition_immunities",()):
                continue
            person.cc_condition = spell['effect']
            person.cc = [spell["lvl"], save, dc]
    features.on_cast(actor, map_obj, turnChoice.name, int(spell["lvl"]), damaged)
    return True


def monster_sequence(actor, weapon):
    """Mixed multiattacks use the right dice, reach and damage type on each roll."""
    order = getattr(actor, "attack_sequences", {}).get(weapon.name)
    if order:
        by_name = {w.name:w for w in actor.weaponList}
        return [by_name[name] for name in order]
    return [weapon] * int(actor.multiAttack.get(weapon.name, 1))


def monster_weapon_average(weapon):
    return weapon.dmgMod + sum(
        count * (sides + 1) / 2
        for count, sides in zip(weapon.diceCount, weapon.diceType)
    )


def monster_weapon_damage(weapon, map_obj, critical=False):
    """Roll each damage component, applying the flat modifier once per hit."""
    return int(weapon.dmgMod) + sum(
        sum(rollDice(int(count), int(sides), map_obj))
        for _ in range(2 if critical else 1)
        for count, sides in zip(weapon.diceCount, weapon.diceType)
    )


def weaponAttack(actor, targets, weap, map_obj):
    """Execute weapon attacks against a list of targets.

    Each attack i uses targets[i % len(targets)] so you can pass one target
    (all attacks on same enemy) or multiple targets (one per attack).
    """
    if not targets:
        return

    sequence = [weap] * (actor.twoAttacks + 1) if actor.is_player else monster_sequence(actor, weap)
    for i, weap in enumerate(sequence):
        target = targets[i % len(targets)]
        if not getattr(target, 'alive', 1):
            continue

        targDistance = actor_to_actor_distance(actor, target, map_obj)
        if targDistance > weap.range / 5:
            dprint(actor.name, 'out of range to hit', target.name, 'with', weap.name)
            safe_log(
                '\t' + actor.name + ' out of range to hit ' + target.name + ' with ' + weap.name
                + ' ... ' + str(targDistance) + ' .. ' + str(weap.range / 5), map_obj
            )
            continue

        resolve_strike(actor, target, weap, map_obj)


def resolve_strike(actor, target, weap, map_obj, *, reaction=False, cleave=False):
    """One hit check for a weapon, including an opportunity attack."""
    from engine import death_knight
    death_knight.attempt(actor, weap, reaction)
    martial.attempted(actor, target, weap, reaction)
    disadvantage = hasattr(map_obj, "party") and forms.disadvantage(actor, target, map_obj)
    disadvantage |= hero_classes.disadvantage(actor,target) or enfeeblement.strength_attack(actor,weap)
    disadvantage |= any(e.name=='Infernal Strike' and e.source is not target
                        for e in getattr(actor,'effects',()))
    prone = features.effect(target, "Prone")
    close = bool(prone and features.nearby(actor, target, map_obj, 5))
    disadvantage |= bool((prone and not close) or features.effect(actor, "Prone") or getattr(actor, "restrained", None))
    if weap.attackType == "Ranged" and features.level(actor,"hunter"):
        disadvantage |= any(t.health > 0 and not t.cc and features.nearby(actor,t,map_obj,5)
                            for t in features.units(map_obj) if t not in features.allies(actor,map_obj))
    advantage = martial.consume_vex(actor, target) or close or features.effect(target,"Shining Smite") or getattr(target,"restrained",None)
    natural = attack_roll(actor, map_obj, disadvantage=disadvantage,
                          advantage=bool(advantage) or getattr(actor, "advantage", False) or forms.invisible(actor) or bool(features.effect(actor, "Prowl")
                          or features.effect(target,'Freezing Trap')))
    modifier = int(weap.attackMod) + (actor.proficiency if actor.is_player else 0)
    if features.effect(actor,'Bless'):
        modifier += sum(rollDice(1,4,map_obj))
    critical = natural == 20 and _can_crit(target)
    safe_log(f"Rolling to Hit against {target.name}: {natural} + {modifier}", map_obj)
    if not _attack_hits(target, natural, modifier, map_obj):
        safe_log(f"{actor.name} misses against {target.ac}", map_obj)
        redirect = forms.redirect(actor, target, weap, map_obj)
        if not redirect:
            if martial.mastery(actor,weap) == "greatsword":
                takeDmg(actor, target, max(0, features.stat(actor,"Strength")), map_obj, "Slashing")
            forms.after_attack(actor, target, weap, map_obj, natural, reaction)
            return
        target = redirect
        critical = False
    safe_log(f"{actor.name} hits against {target.ac}", map_obj)
    if actor.is_player:
        count = int(weap.diceCount) * (2 if critical else 1)
        sides = int(re.findall(r'\d+', weap.diceType)[0])
        dmg = martial.weapon_damage(actor, weap, count, sides, map_obj)
        if cleave:
            dmg -= max(0, features.stat(actor,"Strength"))
        dmg += martial.bonus_damage(actor, target, weap, map_obj, critical)
        dmg += actor.classMeleeDmg([2 if critical else 1], dmg, map_obj=map_obj,
                                   melee=not reaction and weap.attackType == "Melee")
    else:
        dmg = monster_weapon_damage(weap, map_obj, critical)
    if weap.attackType == "Melee":
        dmg += features.melee_adjust(actor, target, map_obj)
    extras = features.on_strike(actor, target, weap, map_obj, critical, reaction)
    from engine.defenses import physical_resistance
    kind = martial.damage_type(weap)
    if kind in ("Bludgeoning", "Slashing", "Piercing") and physical_resistance(target, weap):
        if not features.campaign_magic.bonded(target,map_obj):
            dmg //= 2
    dealt = takeDmg(actor, target, dmg, map_obj, kind, extras=extras,attack=True)
    # An immune target never reaches the damage callback.
    if getattr(actor, "pending_blood", 0):
        actor.pending_blood = 0
    forms.after_attack(actor, target, weap, map_obj, natural, reaction)
    if actor.is_player:
        martial.after_hit(actor, target, weap, map_obj, dealt, reaction)
    return dealt


def takeDmg(actor, target, dmg, map_obj, damage_type="", *, extras=(),attack=False):
    parts = [(dmg,damage_type),*extras]
    reduction = enfeeblement.penalty(actor,map_obj)
    if attack:
        reduction += hero_classes.on_hit(actor,target,map_obj)
    if reduction:
        for index,(amount,kind) in enumerate(parts):
            if reduction<=0:
                break
            parts[index] = (max(0,amount-reduction),kind)
            reduction -= max(0,amount)
    return _apply_damage(actor, target, parts, map_obj)


def _apply_damage(actor, target, parts, map_obj):
    """Mitigate components by type, then make one HP change and concentration check."""
    wound = features.effect(target,'Temporal Wounds')
    if wound and any(amount>0 for amount,_ in parts):
        target.effects.remove(wound)
        parts = [*parts,(sum(rollDice(1,10,map_obj)),'Force')]
    amounts = {}
    for amount, kind in parts:
        if amount > 0:
            amounts[kind] = amounts.get(kind, 0) + int(amount)
    resolved = [(kind, features.mitigate(actor, target, map_obj, kind, amount))
                for kind, amount in amounts.items()]
    resolved = [(kind, amount) for kind, amount in resolved if amount > 0]
    dmg = sum(amount for _, amount in resolved)
    if dmg and (features.effect(target,'Divine Shield') or (
            (dmg>=target.health or dmg>=15 or getattr(target,'reaction_mode','')=='Ask')
            and features.reaction_spell(target,map_obj,'Divine Shield'))):
        features.apply(target,'Divine Shield',target,1,'start')
        return 0
    if dmg:
        reduced = features.evoker.mitigate(actor,target,map_obj,'',dmg)
        if reduced < dmg:
            left = reduced
            kept = []
            for kind,amount in resolved:
                if left>0:
                    kept.append((kind,min(left,amount)))
                    left -= amount
            resolved, dmg = kept, reduced
    if not dmg:
        return 0
    # Resolve this once per damaging event, regardless of the number of damage types.
    if (actor is not target and getattr(actor, "resources", {}).get("Touch of the Grave")
            and actor.health > 0 and target.health > 0 and target not in features.allies(actor,map_obj)
            and "Necrotic" not in getattr(target, "sheet_traits", {}).get("immunities", ())):
        missing = actor.maxHealth - actor.health
        worthwhile = missing >= 5 or target.health > dmg or actor.strategy == "All-in"
        ask = getattr(getattr(map_obj, "graphicsViewer", None), "ask_grave", None)
        mode = getattr(actor, "reaction_mode", "Automatic")
        trigger = ask(actor, target) if mode == "Ask" and ask else worthwhile and mode != "Never"
        if trigger and features.spend(actor, "Touch of the Grave"):
            extra = features.mitigate(actor, target, map_obj, "Necrotic", sum(rollDice(3,4,map_obj)))
            if extra:
                resolved.append(("Necrotic",extra))
                dmg += extra
                takeHealing(actor,actor,extra,map_obj)
                safe_log(f"{actor.name} uses Touch of the Grave for {extra} Necrotic damage.",map_obj)
    bond = features.campaign_magic.bonded(target, map_obj)
    was_up = target.health > 0
    absorbed = min(dmg, getattr(target, "temp_hp", 0))
    target.temp_hp = getattr(target, "temp_hp", 0) - absorbed
    damage_taken = dmg
    dmg -= absorbed
    dprint(actor.name, 'is doing', dmg, 'to', target.name)
    safe_log('\t' + actor.name + ' is doing ' + str(dmg) + ' to ' + target.name, map_obj)

    if not target.is_player:
        target.health -= dmg
        if target.health <= 0:
            target.alive = 0
            dprint(target.name + ' is dead')
    else:
        if 'deathSaves' in target.status and dmg:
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

    # Accumulate damage dealt for player actors (damage tracker).
    if dmg > 0 and getattr(actor, 'is_player', False):
        actor._damage_dealt = getattr(actor, '_damage_dealt', 0) + dmg

    defeated = was_up and target.health <= 0
    if target.health <= 0:
        forms.revert(target, map_obj)
        end_concentration(target, map_obj)
    else:
        concentration_save(target, damage_taken, map_obj)
    for index, (kind, amount) in enumerate(resolved):
        features.on_damage(actor, target, map_obj, kind, amount,
                           defeated and index == len(resolved) - 1)
    if bond:
        takeDmg(actor, bond.source, damage_taken, map_obj)
    return damage_taken


def takeReaction(actor, map_obj, target):
    if features.effect(actor,'Shocking Grasp'):
        return
    if (not actor.reaction or actor in getattr(target, "fancy_footwork", set())
            or not actor.alive or actor.health <= 0 or actor.cc):
        return
    distance = actor_to_actor_distance(actor, target, map_obj)
    weapons = [w for w in actor.weaponList if w.attackType == "Melee"
               and distance <= w.range / 5]
    if not weapons or not features.reaction_allowed(actor,map_obj,f"Opportunity attack against {target.name}"):
        return

    def average(w):
        if not actor.is_player:
            return monster_weapon_average(w)
        sides = int(re.findall(r"[0-9]+", w.diceType)[0])
        return w.dmgMod + w.diceCount * (sides + 1) / 2

    actor.reaction = 0
    safe_log(f"{actor.name} is taking a reaction against {target.name}", map_obj)
    resolve_strike(actor, target, max(weapons, key=average), map_obj, reaction=True)
