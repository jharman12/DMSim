"""Shared attack, interrupt and movement rules. Distances on the board are in hexes."""
from engine import rules, lifecycle, environment
from engine.dice import rollDice, rollSave
from engine.size_utils import (actor_to_actor_distance as distance, get_actor_anchor,
                               actor_min_distance, get_size_cat, compute_footprint, can_place_footprint)
from engine.utils import safe_log


def side(actor, grid):
    return grid.party if actor in grid.party else grid.enemy


def can_react(actor):
    return (actor.alive and actor.health > 0 and getattr(actor, 'reaction', 0)
            and not getattr(actor, 'cc', []) and not rules.incapacitated(actor)
            and 'Slowed' not in getattr(actor, 'timedEffects', {}))


def redirect(target, grid):
    if not can_react(target) or not any(r['kind'] == 'redirect' for r in getattr(target, 'reactions', [])):
        return target
    candidates = [ally for ally in side(target, grid) if ally is not target and ally.alive
                  and get_size_cat(ally) in ('Small', 'Medium') and distance(ally, target, grid) <= 1]
    if not candidates or get_size_cat(target) not in ('Tiny', 'Small', 'Medium'):
        return target
    ally = max(candidates, key=lambda a: a.health)
    a, b = get_actor_anchor(target, grid), get_actor_anchor(ally, grid)
    grid.arrayCenters[a], grid.arrayCenters[b] = ally, target
    target._anchor_coord, ally._anchor_coord = b, a
    target.reaction = 0
    rules.release_grapples(grid)
    safe_log(f'{target.name} redirects the attack to {ally.name}', grid)
    if grid.graphicsViewer is not None:
        for actor, cell in ((target, b), (ally, a)):
            idx = grid.convertToViewerCoords(cell)
            grid.graphicsViewer.moveActor(actor, idx, [idx])
    return ally


def attack(actor, target, grid, modifier, melee, roller=rollDice):
    from engine.battlefield import covered
    if covered(target):
        return False, False, False
    effects = getattr(actor, 'timedEffects', {})
    victim = getattr(target, 'timedEffects', {})
    traits = getattr(actor, 'traits', ())
    if grid.walls and not environment.clear_path(grid, get_actor_anchor(actor, grid), get_actor_anchor(target, grid)):
        return False, False, False
    close = distance(actor, target, grid) <= 1
    advantage = (not environment.sees(target, actor, grid)
                 or lifecycle.aura(actor, grid, 'marshal') or 'Inhaled' in effects
                 or getattr(actor, 'aimed', False) or getattr(target, 'restrained', [])
                 or bool({'Restrained', 'Stunned', 'Paralyzed', 'Petrified'} & victim.keys())
                 or 'Unconscious' in victim
                 or ('Prone' in victim and close)
                 or ('Blood Frenzy' in traits and target.health < target.maxHealth))
    if 'Pack Tactics' in traits:
        advantage = advantage or any(
            ally is not actor and ally.alive and ally.health > 0 and not rules.incapacitated(ally)
            and distance(ally, target, grid) <= 1 for ally in side(actor, grid))
    disadvantage = (environment.sun_penalty(actor, grid) or not environment.sees(actor, target, grid)
                    or bool({'Poisoned', 'Frightened', 'Sap', 'Prone', 'Restrained'} & effects.keys())
                    or getattr(actor, 'restrained', []) or ('Prone' in victim and not close))
    actor.hidden = actor.aimed = False
    rules.clear(actor, 'Sap')
    mode = int(bool(advantage)) - int(bool(disadvantage))
    dice = roller(1 + abs(mode), 20, grid, 'Attack' + {0: '', 1: ' with advantage',
                  -1: ' with disadvantage'}[mode], actor.name)
    natural = (min if mode < 0 else max)(dice)
    total = natural + modifier - getattr(actor, 'exhaustion', 0) * 2
    hit = natural == 20 or total >= int(target.ac)
    if hit and getattr(target, 'altitude', 0):
        target.altitude += 5
        safe_log(f'{target.name} rises to {target.altitude} ft', grid)
    if hit and can_react(target):
        for spec in getattr(target, 'reactions', []):
            if spec['kind'] not in ('parry', 'counter', 'jinx') or (spec.get('melee') and not melee):
                continue
            if spec['kind'] != 'jinx' and (natural == 20 or total >= target.ac + spec['ac']):
                continue
            target.reaction = 0
            safe_log(f"{target.name} uses {spec['name']}", grid)
            hit = spec['kind'] == 'jinx' and not rollSave(actor, 'Wisdom', spec['dc'], grid, magical=True)
            if spec['kind'] == 'counter':
                strike(target, actor, grid)
            break
    safe_log(f"{actor.name} rolls {total} and {'hits' if hit else 'misses'} {target.name}", grid)
    return hit, natural == 20 or (close and ('Paralyzed' in victim or 'Unconscious' in victim)), mode > 0


def defend(target, amount, grid):
    if amount > 0 and can_react(target):
        for spec in getattr(target, 'reactions', []):
            if spec['kind'] in ('halve', 'reduce', 'shield') and rules.spend(target, spec['name']):
                target.reaction = 0
                safe_log(f"{target.name} uses {spec['name']}", grid)
                if spec['kind'] == 'shield':
                    target.tempHP = max(target.tempHP, spec['hp'])
                    break
                if spec['kind'] == 'halve':
                    return amount // 2
                return max(0, amount - sum(rollDice(*spec['dice'], grid)))
    return amount


def strike(actor, target, grid, *, melee=False, weapons=None):
    from engine.combat import weaponAttack, monster_weapon_average
    reach = distance(actor, target, grid) * 5
    options = [w for w in (actor.weaponList if weapons is None else weapons)
               if w.range >= reach and rules.available(actor, w.name)
               and (not melee or w.attackType == 'Melee')]
    if not options:
        return False
    weapon = options[0] if actor.is_player else max(options, key=monster_weapon_average)
    weaponAttack(actor, [target], weapon, grid, count=1, own_turn=False)
    return True


def allowed(actor, coord, grid):
    source = getattr(actor, 'effectSources', {}).get('Frightened')
    if not source or not source.alive:
        return True
    cells = compute_footprint(coord, get_size_cat(actor), grid)
    return all(actor_min_distance(grid._coord_idx[c], source, grid) >= distance(actor, source, grid)
               for c in cells)


def movement_reactions(mover, grid, footprint):
    from engine.combat import takeReaction
    entering = []
    for foe in list(grid.enemy if mover in grid.party else grid.party):
        if not can_react(foe) or not environment.sees(foe, mover, grid):
            continue
        before = distance(foe, mover, grid) * 5
        after = min(actor_min_distance(grid._coord_idx[c], foe, grid) for c in footprint) * 5
        if any(r['kind'] == 'reach' and before > r['range'] >= after
               for r in getattr(foe, 'reactions', [])):
            entering.append(foe)
        flyby = 'Flyby' in getattr(mover, 'traits', ()) and environment.flying(mover, grid)
        if (not getattr(mover, 'disengaged', False) and not flyby
                and any(w.attackType == 'Melee' and before <= w.range < after for w in foe.weaponList)):
            takeReaction(foe, grid, mover)
            if mover.health <= 0 or not rules.movement(mover) or rules.incapacitated(mover):
                return None
    return entering


def displace(source, target, feet, grid):
    """Positive distances push, negative pull. Stop before the first blocked step."""
    origin, start = get_actor_anchor(source, grid), get_actor_anchor(target, grid)
    if not origin or not start or origin == start:
        return
    dx, dy = start[0] - origin[0], start[1] - origin[1]
    sign = 1 if feet > 0 else -1
    steps = grid.distanceCalc(grid._coord_idx[start], grid._coord_idx[origin])
    for i in range(1, abs(feet) // 5 + 1):
        x, y = start[0] + sign*i*dx/steps, start[1] + sign*i*dy/steps
        candidates = (grid._coord_list[j] for j in grid._neighbors_of(get_actor_anchor(target, grid)))
        dest = min(candidates, key=lambda c: 3*(c[0]-x)**2 + (c[1]-y)**2, default=None)
        if not dest or not grid.moveActor(target, dest, forced=True, budget_hexes=1):
            break


def counterspell(caster, grid):
    from engine.combat import takeDmg
    for foe in (grid.enemy if caster in grid.party else grid.party):
        if not can_react(foe):
            continue
        for spec in getattr(foe, 'reactions', []):
            if (spec['kind'] != 'counterspell' or distance(foe, caster, grid) > 12
                    or not environment.sees(foe, caster, grid)
                    or not rules.spend(foe, spec['name'])):
                continue
            foe.reaction = 0
            safe_log(f"{foe.name} uses {spec['name']}", grid)
            if rollSave(caster, 'Constitution', spec['dc'], grid, magical=True):
                rules.apply_condition(caster, spec.get('condition'), grid, foe, spec)
                if spec.get('damage'):
                    parts = rules.roll_parts(spec['damage'], grid)
                    takeDmg(foe, caster, sum(rules.adjusted(caster, parts).values()), grid)
                return True
    return False


def bonus(actor, grid, spec, coord=None):
    kind = spec['kind']
    if not rules.available(actor, spec['name']):
        return False
    if kind == 'hide':
        if not environment.can_hide(actor, grid):
            return False
        actor.hidden = True
    elif kind == 'inhale':
        from engine.special import heal
        if not rules.spend(actor, spec['name']):
            return False
        actor.inhales += 1
        heal(actor, sum(rollDice(3, 12, grid)), grid)
        rules.apply_condition(actor, 'Inhaled', grid, actor)
        return True
    elif kind == 'repair':
        from engine.special import heal
        eligible = [a for a in side(actor, grid) if a.alive and a.health < a.maxHealth
                    and getattr(a, 'creatureType', '') == 'construct' and distance(actor, a, grid) <= 1]
        if not eligible:
            return False
        heal(max(eligible, key=lambda a: a.maxHealth - a.health), sum(rollDice(3, 8, grid)), grid)
    elif kind == 'aim':
        actor.aimed = True
    elif kind == 'disengage':
        actor.disengaged = True
    elif kind == 'barrier':
        if getattr(actor, 'tempHP', 0) >= spec['hp']:
            return False
        actor.tempHP = spec['hp']
    else:
        from engine.targeting import calcMoveHexes
        enemies = grid.enemy if actor in grid.party else grid.party
        foe = min((e for e in enemies if e.alive), key=lambda e: distance(actor, e, grid), default=None)
        if not foe:
            return False
        origin = grid._coord_idx[get_actor_anchor(actor, grid)]
        teleport = kind == 'teleport'
        if spec.get('movementCost', 0) > rules.movement(actor):
            return False
        if teleport:
            speed = spec['range'] // 5
            cells = [i for i, c in enumerate(grid._coord_list)
                     if grid.distanceCalc(origin, i) <= speed and allowed(actor, c, grid)
                     and environment.sight_to(actor, c, grid)
                     and can_place_footprint(c, get_size_cat(actor), grid, actor)
                     and not set(compute_footprint(c, get_size_cat(actor), grid)).intersection(grid.walls)]
        else:
            speed = int(rules.movement(actor) * spec.get('speed', 1) / 5)
            costs = environment.costs(actor, grid, speed) if environment.weighted(grid) else None
            cells = [i for i in calcMoveHexes(actor, grid) if
                     (i in costs if costs is not None else grid.distanceCalc(origin, i) <= speed)]
        if coord is not None:
            dest = grid._coord_idx.get(coord)
            if dest not in cells or dest == origin:
                return False
        else:
            choose = max if spec.get('departure') else min
            dest = choose(cells, key=lambda i: actor_min_distance(i, foe, grid), default=None)
            if dest is None or dest == origin or (not spec.get('departure') and
                    actor_min_distance(dest, foe, grid) >= distance(actor, foe, grid)):
                return False
        if spec.get('departure'):
            if distance(actor, foe, grid) * 5 > spec['departure']['radius']:
                return False
            lifecycle.burst(actor, grid, spec['departure'])
        if not grid.moveActor(actor, grid._coord_list[dest], budget_hexes=speed,
                              safe=not spec.get('strike'), forced=teleport):
            return False
        if spec.get('movementCost'):
            actor.movementSpent += spec['movementCost']
            actor.leaped = True
        if spec.get('aim') and distance(actor, foe, grid) <= 1:
            actor.aimed = True
    return rules.spend(actor, spec['name'])


def legendary(actor, grid):
    from engine import special
    if not actor.alive or rules.incapacitated(actor) or actor.legActions < 1:
        return
    foes = grid.enemy if actor in grid.party else grid.party
    target = min((e for e in foes if e.alive), key=lambda e: distance(actor, e, grid), default=None)
    if not target:
        return
    for spec in list(getattr(actor, 'specialActions', {}).values()) + getattr(actor, 'legendaryOptions', []):
        name, cost = spec['name'], spec.get('cost', 1)
        if spec.get('timing') != 'legendary' or cost > actor.legActions or not rules.available(actor, name):
            continue
        if spec.get('noShield') and getattr(actor, 'shieldHP', 0):
            continue
        if spec.get('once') and name in getattr(actor, 'legendaryUsed', set()):
            continue
        if 'shape' in spec:
            score, coord, _ = special.suggest(actor, grid, spec)
            used = score > 0 and special.resolve(actor, grid, name, coord)
        else:
            if spec.get('bloodied') and actor.health * 2 > actor.maxHealth:
                continue
            used = bonus(actor, grid, spec)
            if spec.get('strike') and actor.alive and actor.health > 0 and not rules.incapacitated(actor):
                for _ in range(spec.get('attacks', 1)):
                    if target.alive and strike(actor, target, grid, weapons=actor.legActionWeapon):
                        used = True
            if used:
                safe_log(f'{actor.name} uses {name}', grid)
        if used:
            actor.legendaryUsed.add(name)
            actor.legActions -= cost
            return
    if strike(actor, target, grid, weapons=actor.legActionWeapon):
        actor.legActions -= 1
