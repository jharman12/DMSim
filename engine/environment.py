"""Light, senses, exposure and travel on the shared two-dimensional combat map."""
from heapq import heappop, heappush

from engine.size_utils import (compute_footprint, get_actor_anchor,
                               get_actor_anchor_index, get_size_cat)
from engine.utils import safe_log

LIGHTS = ('Bright', 'Sunlight', 'Dim', 'Darkness')
TILES = ('Running water', 'Difficult ground', 'Climb', 'Loose earth',
         'Shade', 'Sunlight', 'Darkness', 'Smoke', 'Silence')
DEFAULTS = dict(light='Bright', flight=True, lair=False)


def settings(grid):
    return getattr(grid, 'environment', DEFAULTS)


def load(grid, data):
    if not isinstance(data, dict):
        raise ValueError('Invalid environment')
    values = {key: data.get(key, default) for key, default in DEFAULTS.items()}
    if (values['light'] not in LIGHTS or type(values['flight']) is not bool
            or type(values['lair']) is not bool):
        raise ValueError('Invalid lighting, flight or lair setting')
    layers = data.get('tiles', {})
    if not isinstance(layers, dict):
        raise ValueError('Invalid terrain')
    tiles = {}
    for name, indices in layers.items():
        if name not in TILES or not isinstance(indices, list) or any(
                type(i) is not int or not 0 <= i < len(grid._coord_list) for i in indices):
            raise ValueError('Invalid environment hex')
        tiles[name] = {grid._coord_list[i] for i in indices}
    grid.environment = values
    grid.terrain = tiles


def dump(grid):
    return dict(settings(grid), tiles={name: sorted(grid._coord_idx[c] for c in cells)
                                      for name, cells in getattr(grid, 'terrain', {}).items() if cells})


def profile(actor):
    return getattr(actor, 'environmentTraits', {})


def prepare_actor(actor, grid):
    traits = profile(actor)
    if 'walk' in traits:
        # Normalize every step against one turn budget so a mode switch grants no extra move.
        actor.travelSpeed = max(traits['walk'],
                                traits.get('fly', 0) if settings(grid)['flight'] else 0,
                                traits.get('swim', 0) if tiles(grid, 'Running water') else 0,
                                traits.get('burrow', 0) if tiles(grid, 'Loose earth') else 0,
                                traits.get('climb', 0) if tiles(grid, 'Climb') else 0)
        actor.speed = actor.maxSpeed = actor.travelSpeed
    if traits.get('lair'):
        bonus = int(settings(grid)['lair'] and actor in grid.enemy)
        actor.lairBonus = bonus
        actor.legRes = actor.maxLegRes + bonus
        actor.legActions = actor.maxLegActions + bonus


def prepare(grid):
    # Run once per fresh encounter, before reactions or legendary saves can fire.
    for actor in grid.party + grid.enemy:
        prepare_actor(actor, grid)


def tiles(grid, name):
    return getattr(grid, 'terrain', {}).get(name, ())


def footprint(actor, grid):
    anchor = get_actor_anchor(actor, grid)
    return compute_footprint(anchor, get_size_cat(actor), grid) if anchor is not None else []


def on(actor, grid, name):
    cells = tiles(grid, name)
    return bool(cells) and any(c in cells for c in footprint(actor, grid))


def in_zone(coord, grid, key):
    return any(zone['spec'].get(key) and
               grid.distanceCalc(grid._coord_idx[zone['center']], grid._coord_idx[coord])*5 <= zone['radius']
               for zone in getattr(grid, 'hazards', ()))


def light(coord, grid):
    if in_zone(coord, grid, 'darkness') or coord in tiles(grid, 'Darkness'):
        return 'Darkness'
    if coord in tiles(grid, 'Shade'):
        return 'Dim'
    if coord in tiles(grid, 'Sunlight'):
        return 'Sunlight'
    level = settings(grid)['light']
    if level != 'Sunlight':
        for source in grid.party + grid.enemy:
            radius = profile(source).get('dimAura')
            if radius and source.alive:
                from engine.rules import incapacitated
                origin = get_actor_anchor_index(source, grid)
                if (origin is not None and not incapacitated(source)
                        and grid.distanceCalc(origin, grid._coord_idx[coord])*5 <= radius):
                    level = 'Dim'
    if level in ('Dim', 'Darkness'):
        for source in grid.party + grid.enemy:
            radius = profile(source).get('lamp')
            if radius and source.alive:
                origin = get_actor_anchor_index(source, grid)
                if origin is not None and clear_path(grid, grid._coord_list[origin], coord):
                    distance = grid.distanceCalc(origin, grid._coord_idx[coord])*5
                    if distance and profile(source).get('cone'):
                        from engine.targeting import hex_calc_hexes
                        foes = grid.enemy if source in grid.party else grid.party
                        anchors = [get_actor_anchor_index(t, grid) for t in foes if t.alive]
                        aim = min((i for i in anchors if i is not None),
                                  key=lambda i: grid.distanceCalc(origin, i), default=None)
                        if aim is None or grid._coord_idx[coord] not in hex_calc_hexes(
                                origin, aim, 2*radius//5, grid):
                            continue
                    if distance <= radius:
                        return 'Bright'
                    if distance <= radius*2:
                        level = 'Dim'
    return level


def sunny(actor, grid):
    return any(light(c, grid) == 'Sunlight' for c in footprint(actor, grid))


def sun_penalty(actor, grid):
    return bool(profile(actor).get('sunSensitive') and sunny(actor, grid))


def can_hear(listener, source, grid):
    return ('Deafened' not in getattr(listener, 'timedEffects', {})
            and not on(listener, grid, 'Silence') and not on(source, grid, 'Silence'))


def ray(grid, start, end):
    """Intermediate centers along a doubled-height hex ray, with symmetric tie breaks."""
    steps = int(grid.distanceCalc(grid._coord_idx[start], grid._coord_idx[end]))
    cell = start
    for i in range(1, steps):
        x, y = (start[k]*(steps-i) + end[k]*i for k in (0, 1))
        cell = min((grid._coord_list[j] for j in grid._neighbors_of(cell)),
                   key=lambda c: (3*(c[0]*steps-x)**2 + (c[1]*steps-y)**2, c))
        yield cell


def clear_path(grid, start, end):
    walls = getattr(grid, 'walls', ())
    if start is None or end is None:
        return False
    return not walls or not any(c in walls for c in ray(grid, start, end))


def sight_to(observer, coord, grid):
    start = get_actor_anchor(observer, grid)
    if start is None or coord not in grid._coord_idx or not clear_path(grid, start, coord):
        return False
    if start == coord:
        return True
    senses = profile(observer)
    feet = grid.distanceCalc(grid._coord_idx[start], grid._coord_idx[coord])*5
    if (senses.get('blindsight', 0) >= feet and (not senses.get('echolocation')
            or (can_hear(observer, observer, grid) and coord not in tiles(grid, 'Silence')))):
        return True
    if 'Blinded' in getattr(observer, 'timedEffects', {}):
        return False
    smoke = tiles(grid, 'Smoke')
    if smoke and (start in smoke or coord in smoke or any(c in smoke for c in ray(grid, start, coord))):
        return False
    if senses.get('truesight', 0) >= feet:
        return True
    if any(z['spec'].get('darkness') for z in getattr(grid, 'hazards', ())):
        if any(in_zone(c, grid, 'darkness') for c in (start, coord, *ray(grid, start, coord))):
            return False
    return light(coord, grid) != 'Darkness' or senses.get('darkvision', 0) >= feet


def sees(observer, target, grid):
    if observer is target:
        return True
    if getattr(target, 'hidden', False) or 'Invisible' in getattr(target, 'timedEffects', {}):
        from engine.size_utils import actor_to_actor_distance
        if max(profile(observer).get('blindsight', 0), profile(observer).get('truesight', 0)) < (
                actor_to_actor_distance(observer, target, grid) * 5):
            return False
    return any(sight_to(observer, c, grid) for c in footprint(target, grid))


def start(actor, grid):
    from engine.combat import takeDmg
    from engine import rules
    traits = profile(actor)
    actor.hidden = False
    if traits.get('sunDamage') and sunny(actor, grid):
        safe_log(f'{actor.name} is exposed to sunlight', grid)
        takeDmg(actor, actor, traits['sunDamage'], grid, 'Radiant')
    if actor.alive and 'Burning' in getattr(actor, 'timedEffects', {}):
        from engine.dice import rollDice
        if on(actor, grid, 'Running water'):
            rules.clear(actor, 'Burning')
        else:
            takeDmg(actor.effectSources['Burning'], actor, rollDice(1, 4, grid)[0], grid, 'Fire')


def finish(actor, grid):
    from engine.combat import takeDmg
    damage = profile(actor).get('waterDamage')
    if damage and on(actor, grid, 'Running water'):
        safe_log(f'{actor.name} ends its turn in running water', grid)
        takeDmg(actor, actor, damage, grid, 'Acid')


def can_hide(actor, grid):
    return (profile(actor).get('shadowStealth') and
            all(light(c, grid) in ('Dim', 'Darkness') for c in footprint(actor, grid)))


def flying(actor, grid):
    return bool(settings(grid)['flight'] and profile(actor).get('fly'))


def step_cost(actor, grid, coord):
    traits = profile(actor)
    base = getattr(actor, 'travelSpeed', traits.get('walk', actor.speed))
    walk = traits.get('walk', base)
    fly = traits.get('fly', 0) if flying(actor, grid) else 0
    cells = compute_footprint(coord, get_size_cat(actor), grid)
    cost = 1
    for c in cells:
        if c in tiles(grid, 'Loose earth'):
            speed = max(fly, traits.get('burrow', 0))
        elif c in tiles(grid, 'Running water'):
            speed = max(fly, traits.get('swim', 0), walk / 2)
        elif c in tiles(grid, 'Climb'):
            speed = max(fly, traits.get('climb', 0), walk / 2)
        elif c in tiles(grid, 'Difficult ground') or in_zone(c, grid, 'difficult'):
            speed = max(fly, walk / 2)
        else:
            speed = max(fly, walk)
        if not speed:
            return float('inf')
        cost = max(cost, base / speed)
    return cost


def weighted(grid):
    return (any(tiles(grid, k) for k in TILES[:4])
            or any(z['spec'].get('difficult') for z in getattr(grid, 'hazards', ())))


def costs(actor, grid, limit, goal=None):
    """Minimum movement paid to reach each legal hex, in five-foot increments."""
    from engine.tactics import allowed
    start = get_actor_anchor_index(actor, grid)
    best = {start: 0}
    queue = [(0, start)]
    walls = grid.walls
    size = get_size_cat(actor)
    while queue:
        spent, i = heappop(queue)
        if spent != best[i]:
            continue
        if i == goal:
            break
        if spent >= limit:
            continue
        for j in grid._neighbors_of(grid._coord_list[i]):
            c = grid._coord_list[j]
            if best.get(j, limit+1) <= spent+1 or not allowed(actor, c, grid):
                continue
            if walls and not walls.isdisjoint(compute_footprint(c, size, grid)):
                continue
            total = spent + step_cost(actor, grid, c)
            if total <= limit and total < best.get(j, limit+1):
                best[j] = total
                heappush(queue, (total, j))
    return best
