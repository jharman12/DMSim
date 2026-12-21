"""Opt-in controlled mounts. The steed occupies an adjacent footprint on a 2D board."""

from heapq import heappop, heappush

from engine import features as f
from engine.size_utils import get_actor_anchor, can_place_footprint, compute_footprint
from engine.utils import safe_log


def attach(team):
    from model.monster import Monster
    from model.weapon import WeaponNew

    for rider in list(team):
        if f.level(rider, "death_knight") < 5:
            continue
        choice = getattr(rider, "sheet_traits", {}).get("steed", False)
        kind = "Undead" if choice is True else str(choice).strip().title()
        if kind not in ("Undead", "Fiend", "Celestial", "Fey") or getattr(rider, "steed", None) in team:
            continue
        bonus = rider.proficiency + f.stat(rider, "Charisma")
        slam = WeaponNew("Otherworldly Slam", "Melee", 5, bonus, [8], [1], 2)
        slam.damage_type = {"Celestial": "Radiant", "Fey": "Psychic"}.get(kind, "Necrotic")
        stats = dict(Strength=18, Dexterity=12, Constitution=14, Intelligence=6, Wisdom=12, Charisma=8)
        steed = Monster(f"{rider.name} - {kind} Steed", 12, 25, 60, stats, [slam], "Large", {}, 0, {})
        steed.owner = rider
        steed.is_steed = True
        steed.creature_type = kind
        rider.steed = steed
        team.append(steed)


def follow_rider(rider, grid):
    steed = rider.steed
    if not steed.alive or steed.cc or getattr(steed, "restrained", []):
        return False
    anchor = get_actor_anchor(rider, grid)
    if anchor is None or steed not in f.units(grid):
        return False
    if f.nearby(rider, steed, grid, 5):
        return True
    # Use a neighboring Large footprint. Do not overlap a rider, wall or creature.
    # At a map edge every adjacent anchor can overlap the rider. A Large
    # token can still touch the rider with a non-anchor part of its footprint.
    adjacent = [grid._coord_list[i] for i in grid._neighbors_of(anchor)]
    candidates = dict.fromkeys(
        adjacent + [grid._coord_list[i] for cell in adjacent for i in grid._neighbors_of(cell)]
    )
    for coord in candidates:
        if not any(cell in adjacent for cell in compute_footprint(coord, "Large", grid)):
            continue
        if not can_place_footprint(coord, "Large", grid, steed):
            continue
        if any(c in grid.walls for c in compute_footprint(coord, "Large", grid)):
            continue
        grid.repositionActor(steed, coord)
        viewer = getattr(grid, "graphicsViewer", None)
        if viewer and steed in viewer.character_objs:
            viewer.moveActor(
                steed,
                grid.convertToViewerCoords(coord),
                [grid.convertToViewerCoords(c) for c in compute_footprint(coord, "Large", grid)],
            )
        return True
    return False


STRIDE = "Ghostly Stride"


def initiative(order, grid, position=True):
    """A controlled mount shares initiative, with its actions resolved by the rider."""
    for actor in order:
        if getattr(actor, "is_steed", False) and actor.owner in order:
            order[actor] = order[actor.owner]
            if position:
                follow_rider(actor.owner, grid)


def begin(rider, grid):
    steed = rider.steed
    rider.phasing = False
    rider.mounted = (
        steed.alive
        and not steed.cc
        and not getattr(steed, "restrained", None)
        and f.nearby(rider, steed, grid, 5)
    )
    if rider.mounted:
        rider.speed = steed.speed


def end(rider, grid):
    rider.phasing = False
    steed = rider.steed
    if not steed.alive or steed.cc or not rider.alive or (rider.health > 0 and not rider.cc):
        return
    from engine.combat import resolve_strike

    enemies = grid.enemy if rider in grid.party else grid.party
    for target in enemies:
        if target.alive and f.nearby(steed, target, grid, 5):
            resolve_strike(steed, target, steed.weaponList[0], grid)
            break


def can_phase(actor):
    return (
        getattr(actor, "mounted", False)
        and actor.steed.alive
        and (actor.phasing or actor.resources.get(STRIDE, 0))
    )


def routes(actor, grid, budget):
    """Ghostly Stride treats objects and creatures as difficult terrain."""
    start = get_actor_anchor(actor, grid)
    queue = [(0, start)]
    costs = {start: 0}
    parents = {start: None}
    while queue:
        spent, current = heappop(queue)
        if spent != costs[current] or spent >= budget:
            continue
        for index in grid._neighbors_of(current):
            step = grid._coord_list[index]
            blocked = step in grid.walls or grid.arrayCenters[step] not in ("", actor, actor.steed)
            total = spent + (2 if blocked else 1)
            if total <= budget and total < costs.get(step, budget + 1):
                costs[step] = total
                parents[step] = current
                heappush(queue, (total, step))
    return costs, parents


def cost(actor, grid, coord):
    return routes(actor, grid, actor.speed // 5)[0].get(coord)


def path(actor, grid, destination, budget):
    _, parents = routes(actor, grid, budget)
    if destination not in parents:
        return None
    steps = []
    while parents[destination] is not None:
        steps.append(destination)
        destination = parents[destination]
    return steps[::-1]


def enter(actor, grid):
    if not actor.phasing:
        actor.resources[STRIDE] -= 1
        actor.phasing = True
        safe_log(f"{actor.steed.name} uses {STRIDE}.", grid)
