"""Summons, targetable battlefield objects and timed ground effects."""
from copy import deepcopy
from engine import rules, lifecycle, environment
from engine.dice import rollDice
from engine.size_utils import (get_actor_anchor, get_actor_anchor_index, actor_min_distance,
                               actor_to_actor_distance, compute_footprint, get_size_cat, hex_count)
from engine.utils import safe_log


def covered(actor):
    source = getattr(actor, 'effectSources', {}).get('Stunned')
    return bool(getattr(source, 'objectSpec', {}).get('tomb'))


def merge_target(actor, grid):
    if not lifecycle.config(actor).get('merge'):
        return None
    allies = grid.party if actor in grid.party else grid.enemy
    return next((ally for ally in allies if ally is not actor and ally.alive
                 and lifecycle.config(ally).get('merge') and actor_to_actor_distance(actor, ally, grid) <= 1), None)


def merge(actor, grid):
    other = merge_target(actor, grid)
    if not other:
        return False
    sizes = ['Medium', 'Large', 'Huge', 'Gargantuan']
    rank = min(3, 1 + max(sizes.index(get_size_cat(a)) for a in (actor, other)))
    cells = compute_footprint(get_actor_anchor(other, grid), sizes[rank], grid)
    if any(c in grid.walls or grid.arrayCenters[c] not in ('', actor, other) for c in cells):
        return False
    for c, occupant in grid.arrayCenters.items():
        if occupant is actor or occupant is other:
            grid.arrayCenters[c] = ''
    for c in cells:
        grid.arrayCenters[c] = other
    actor.alive = 0
    other.health += actor.health
    other.maxHealth += actor.maxHealth
    other.mergedCount += actor.mergedCount
    other.size = sizes[rank]
    other.multiAttack[other.weaponList[0].name] = 1 + rank
    grid.refreshTokens = True
    rules.release_grapples(grid)
    safe_log(f'{actor.name} merges into {other.name}', grid)
    return True


def objects(grid):
    return [a for a in grid.party + grid.enemy if a.alive and getattr(a, 'objectSpec', None)]


def enemies(owner, grid):
    return [a for a in lifecycle.creatures(grid) if (a in grid.party) != (owner in grid.party)]


def place(owner, grid, actor, center, radius):
    if center not in grid._coord_idx:
        return False
    origin = grid._coord_idx[center]
    cells = sorted(range(len(grid._coord_list)), key=lambda i: grid.distanceCalc(origin, i))
    for i in cells:
        if grid.distanceCalc(origin, i) * 5 > radius:
            break
        coord = grid._coord_list[i]
        footprint = compute_footprint(coord, get_size_cat(actor), grid)
        if len(footprint) != hex_count(actor) or any(grid.arrayCenters[c] or c in grid.walls for c in footprint):
            continue
        for c in footprint:
            grid.arrayCenters[c] = actor
        actor._anchor_coord = coord
        actor.owner = owner
        actor.catalog_name = actor.name
        if not hasattr(grid, 'nextSpawnId'):
            grid.nextSpawnId = max([getattr(a, 'actor_id', 0) for a in grid.party + grid.enemy] + [0]) + 1
        actor.actor_id = grid.nextSpawnId
        grid.nextSpawnId += 1
        names = {a.name for a in grid.party + grid.enemy}
        actor.name = f'{actor.catalog_name} #{actor.actor_id}'
        while actor.name in names:
            actor.name += '+'
        (grid.party if owner in grid.party else grid.enemy).append(actor)
        environment.prepare_actor(actor, grid)
        if not hasattr(grid, 'newActors'):
            grid.newActors = []
        grid.newActors.append(actor)
        safe_log(f'{owner.name} creates {actor.name} at {coord}', grid)
        return True
    safe_log(f'No room to place {actor.name}', grid)
    return False


def sync(grid, order, encounter=None):
    """Insert creatures immediately after their owner, before removing casualties."""
    created = getattr(grid, 'newActors', [])
    if created:
        for actor in created:
            if encounter is not None:
                encounter.totalList.append(actor)
            if getattr(actor, 'objectSpec', None):
                continue
            entries = list(order.items())
            index = list(order).index(actor.owner) + 1 if actor.owner in order else len(order)
            if encounter is not None and index <= encounter.curTurn:
                encounter.curTurn += 1
            pending = getattr(grid, 'pendingTurns', None)
            if pending is not None:
                if actor.owner is grid.currentActor:
                    pending.insert(0, actor)
                elif actor.owner in pending:
                    pending.insert(pending.index(actor.owner) + 1, actor)
            entries.insert(index, (actor, order.get(actor.owner, 0)))
            order.clear()
            order.update(entries)
        created.clear()
        if encounter is not None:
            grid.refreshTokens = True
    for side in (grid.party, grid.enemy):
        if not any(a.alive and not getattr(a, 'objectSpec', None) for a in side):
            for a in side:
                if getattr(a, 'objectSpec', None):
                    release(a)
                a.alive = 0


def nearby_remains(actor, grid):
    name = lifecycle.config(actor).get('raiseSpirit')
    if not name or name not in getattr(actor, 'templates', {}):
        return None
    if sum(getattr(a, 'owner', None) is actor for a in lifecycle.creatures(grid)) >= 7:
        return None
    return next((entry for entry in getattr(grid, 'remains', []) if entry[0] in grid._coord_idx
                 and actor_min_distance(grid._coord_idx[entry[0]], actor, grid) <= 2), None)


def raise_spirit(actor, grid):
    remains = nearby_remains(actor, grid)
    if not remains or not summon(actor, grid, lifecycle.config(actor)['raiseSpirit'], remains[0], 5):
        return False
    grid.remains.remove(remains)
    return True


def summon(owner, grid, name, center, radius=10, label=None):
    template = getattr(owner, 'templates', {}).get(name)
    if not template:
        return False
    actor = deepcopy(template)
    actor.name = label or name
    if not isinstance(center, tuple):
        center = get_actor_anchor(center, grid)
    return place(owner, grid, actor, center, radius)


def make_object(owner, grid, spec, coord, target=None, damage=0):
    from model.monster import monster_from_record
    echo = spec.get('echo')
    record = dict(type='object', ac=target.ac if echo else spec['ac'],
                  hp=max(1, damage) if echo else spec.get('hp', 1),
                  modDict=target.modDict if echo else {k: 10 for k in rules.ABILITIES},
                  size=target.size if echo else spec.get('size', 'Small'), speed=0, weaponList=[],
                  damageResistances=spec.get('resist', []), damageImmunities=spec.get('immune', []),
                  damageVulnerabilities=spec.get('vulnerable', []))
    obj = monster_from_record(spec['name'], record)
    if echo:
        obj.saveBonuses = {k: target.saveBonuses.get(k, (target.modDict[k]-10)//2 +
                           (getattr(target, 'proficiency', 0) if k in target.saveProficiencies else 0))
                           for k in rules.ABILITIES}
    obj.objectSpec = spec
    obj.linked = target
    obj.altitude = spec.get('height', 0)
    obj.ticks = 0
    if not place(owner, grid, obj, coord, spec.get('placement', 0)):
        return False
    if spec.get('bind'):
        rules.apply_condition(target, 'Restrained', grid, obj,
                              dict(ongoing=spec.get('ongoing'), escape=spec.get('escape')))
        if spec.get('tomb'):
            rules.apply_condition(target, 'Stunned', grid, obj)
            if target.effectSources.get('Stunned') is obj:
                target.timedEffects['Stunned'] = None
        if target.effectSources.get('Restrained') is obj:
            target.timedEffects['Restrained'] = None
    if spec.get('chase'):
        acquire(obj, grid)
    return True


def acquire(obj, grid):
    targets = [t for t in enemies(obj, grid) if actor_to_actor_distance(obj, t, grid) <= 12]
    obj.ticks = 0
    obj.linked = targets[rollDice(1, len(targets), grid)[0]-1] if len(targets) > 1 else next(iter(targets), None)
    if obj.linked:
        safe_log(f'{obj.name} targets {obj.linked.name}', grid)
    if obj.linked and obj.objectSpec['chase'] == 'acid':
        rules.apply_condition(obj.linked, 'Frozen', grid, obj)
        if obj.linked.effectSources.get('Frozen') is obj:
            obj.linked.timedEffects['Frozen'] = None


def release(obj):
    if obj.linked:
        for effect in ('Restrained', 'Frozen', 'Stunned'):
            if getattr(obj.linked, 'effectSources', {}).get(effect) is obj:
                rules.clear(obj.linked, effect)


def unlink(actor, grid):
    if getattr(actor, 'objectSpec', None):
        release(actor)
        unlock = actor.objectSpec.get('unlock')
        if unlock:
            actor.owner.fieldLocks.discard(unlock)
    for zone in list(getattr(grid, 'hazards', [])):
        if zone['owner'] is actor:
            grid.hazards.remove(zone)
            grid.zonesChanged = True
    for obj in objects(grid):
        if (obj.owner is actor and not obj.objectSpec.get('height')) or (
                obj.linked is actor and not obj.objectSpec.get('chase')):
            release(obj)
            obj.alive = 0


def chase(obj, grid):
    from engine.tactics import displace
    if not obj.alive:
        return
    if not obj.linked or not obj.linked.alive:
        acquire(obj, grid)
    target = obj.linked
    if not target:
        return
    acid = obj.objectSpec['chase'] == 'acid'
    count = max(2, 16 - 2*obj.ticks)
    damage = ['10d6', 'Acid'] if acid else [f'{count}d6', 'Poison']
    lifecycle.pulse(obj, target, grid, dict(damage=[damage]))
    obj.ticks += 1
    if not target.alive:
        release(obj)
        acquire(obj, grid)
        return
    displace(target, obj, -10, grid)
    if actor_to_actor_distance(obj, target, grid) <= 1:
        splash = dict(damage=[['12d12', 'Acid']]) if acid else dict(fixed=[(10 * count, 'Poison')])
        lifecycle.burst(obj, grid, dict(radius=20 if acid else 120, **splash,
                        save='Dexterity', dc=20, half=True, push=10 if acid else 0))
        release(obj)
        if obj.alive:
            acquire(obj, grid)


def add_zone(owner, grid, spec, coord):
    if not hasattr(grid, 'hazards'):
        grid.hazards = []
    grid.hazards.append(dict(owner=owner, spec=spec, center=coord, radius=spec['radius'],
                             created=getattr(owner, 'turnNumber', 0), seen={}))
    grid.zonesChanged = True
    safe_log(f"{owner.name} creates {spec['name']} at {coord}", grid)


def touch(actor, grid, when='enter'):
    if not getattr(grid, 'hazards', None) or not actor.alive or getattr(actor, 'objectSpec', None) or covered(actor):
        return
    for zone in list(grid.hazards):
        spec = zone['spec']
        if spec.get('trigger', 'enter') != when or (actor is zone['owner'] and spec.get('excludeOwner')):
            continue
        if actor_min_distance(grid._coord_idx[zone['center']], actor, grid)*5 > zone['radius']:
            continue
        key = (actor, spec['name'])
        serial = getattr(grid, 'turnSerial', 0)
        if any(z['seen'].get(key) == serial for z in grid.hazards):
            continue
        zone['seen'][key] = serial
        if spec.get('ground') and environment.flying(actor, grid):
            continue
        lifecycle.pulse(zone['owner'], actor, grid, spec)


def start(actor, grid):
    cfg = lifecycle.config(actor)
    for name, coord in getattr(actor, 'pendingRaises', []):
        summon(actor, grid, name, coord)
    actor.pendingRaises = []
    for obj in objects(grid):
        spec = obj.objectSpec
        if not obj.alive:
            continue
        if obj.owner is not actor:
            if not obj.altitude or obj.owner.alive:
                continue
            remaining = [a for a in lifecycle.creatures(grid) if lifecycle.config(a).get('prince')
                         and (a in grid.party) == (obj in grid.party)]
            if not remaining:
                obj.alive = 0
                continue
            obj.owner = remaining[0]
            if actor is not obj.owner:
                continue
        if spec.get('height'):
            obj.altitude = max(0, obj.altitude - 10)
            if obj.altitude <= 0:
                lifecycle.burst(obj, grid, spec['burst'])
                obj.alive = 0
        elif spec.get('echo') and obj.linked.alive:
            lifecycle.pulse(obj, obj.linked, grid, spec)
    for zone in list(getattr(grid, 'hazards', [])):
        zone['seen'].clear()
        if zone['owner'] is actor:
            spec = zone['spec']
            if actor.turnNumber - zone['created'] >= spec.get('duration', 100) and not spec.get('untilEnd'):
                grid.hazards.remove(zone)
            else:
                zone['radius'] = min(spec.get('cap', 10000), zone['radius'] + spec.get('growth', 0))
            grid.zonesChanged = True
    if cfg.get('flood') and actor.turnNumber == 1:
        edges = grid.walls or [c for c in grid._coord_list if len(grid.neighbors(c)) < 6]
        if edges:
            add_zone(actor, grid, cfg['flood'], min(sorted(edges), key=lambda c:
                     actor_min_distance(grid._coord_idx[c], actor, grid)))
    touch(actor, grid)


def finish(actor, grid):
    touch(actor, grid, 'end')
    for obj in objects(grid):
        if obj.owner is actor and obj.objectSpec.get('chase'):
            chase(obj, grid)
    for zone in list(getattr(grid, 'hazards', [])):
        if zone['owner'] is actor and zone['spec'].get('untilEnd') and actor.turnNumber > zone['created']:
            grid.hazards.remove(zone)
            grid.zonesChanged = True


def suggest(owner, grid, spec):
    origin = get_actor_anchor_index(owner, grid)
    foes = enemies(owner, grid)
    if not foes:
        return 0, None, []
    target = min(foes, key=lambda a: actor_to_actor_distance(owner, a, grid))
    cells = [i for i, c in enumerate(grid._coord_list)
             if grid.distanceCalc(origin, i)*5 <= spec['range'] and c not in grid.walls
             and (not spec.get('create') or not grid.arrayCenters[c])
             and (not spec.get('sight') or environment.sight_to(owner, c, grid))]
    if not cells:
        return 0, None, []
    aim = min(cells, key=lambda i: actor_min_distance(i, target, grid))
    if spec.get('zone') and actor_min_distance(aim, target, grid)*5 > spec['radius']:
        return 0, None, []
    coord = grid._coord_list[aim]
    return spec.get('score', 45), coord, [coord]


def resolve(owner, grid, spec, coord):
    from engine.special import area
    if (not rules.available(owner, spec['name']) or coord in grid.walls or
            not area(owner, grid, spec, grid._coord_idx.get(coord))):
        return False
    if spec.get('create'):
        if not make_object(owner, grid, spec['create'], coord):
            return False
        if spec['create'].get('unlock'):
            owner.fieldLocks.add(spec['name'])
            return True
    else:
        add_zone(owner, grid, spec['zone'], coord)
    return rules.spend(owner, spec['name'])


def sync_overlays(grid, viewer):
    if not getattr(grid, 'zonesChanged', False):
        return
    for key in list(viewer._persistent_zones):
        if key.startswith('Hazard / '):
            viewer.remove_persistent_zone(key)
    for i, zone in enumerate(grid.hazards):
        center = grid._coord_idx[zone['center']]
        indices = [grid.convertToViewerCoords(c) for j, c in enumerate(grid._coord_list)
                   if grid.distanceCalc(center, j)*5 <= zone['radius']]
        viewer.add_persistent_zone(f"Hazard / {i} / {zone['spec']['name']}", indices)
    grid.zonesChanged = False
