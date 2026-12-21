"""Special actions share targeting, resource checks and resolution in both modes."""
from engine import rules
from engine.dice import rollSave, rollDice
from engine.size_utils import get_actor_anchor_index, actor_to_actor_distance
from engine.targeting import hex_calc_hexes
from engine.utils import safe_log


def area(actor, grid, spec, aim):
    origin = get_actor_anchor_index(actor, grid)
    shape = spec['shape']
    if origin is None:
        return []
    if shape == 'emanation':
        aim = origin
    if aim is None or not 0 <= aim < len(grid._coord_list):
        return []
    radius = spec.get('radius', 0) // 5
    if shape == 'cone':
        return hex_calc_hexes(origin, aim, radius, grid) if aim != origin else []
    if grid.distanceCalc(origin, aim) * 5 > spec.get('range', 0):
        return []
    if shape == 'single':
        return [aim]
    return [i for i in range(len(grid._coord_list)) if grid.distanceCalc(aim, i) <= radius]


def victims(actor, grid, spec, indices):
    allies = grid.party if actor in grid.party else grid.enemy
    targets = []
    for i in indices:
        target = grid.arrayCenters[grid._coord_list[i]]
        if not target or not target.alive or target in targets:
            continue
        if target is actor and spec['shape'] != 'sphere':
            continue
        if spec.get('enemiesOnly') and target in allies:
            continue
        if getattr(target, 'creatureType', '') in spec.get('exclude', []):
            continue
        targets.append(target)
    return targets


def suggest(actor, grid, spec):
    """Aim at occupied hexes and at midpoints that can catch grouped targets."""
    origin = get_actor_anchor_index(actor, grid)
    allies = grid.party if actor in grid.party else grid.enemy
    enemies = grid.enemy if actor in grid.party else grid.party
    aims = {i for i, c in enumerate(grid._coord_list) if grid.arrayCenters[c] in enemies}
    if spec['shape'] == 'emanation':
        aims = {origin}
    elif spec['shape'] == 'sphere':
        # Score only occupied cells for each possible center.
        occupied = [i for i, c in enumerate(grid._coord_list) if grid.arrayCenters[c]]
        aims = [i for i in range(len(grid._coord_list))
                if grid.distanceCalc(origin, i) * 5 <= spec['range']]
    parts = rules.roll_parts(spec.get('damage', []), grid, average=True)
    best = (0, None, [])
    for aim in sorted(aims):
        if spec['shape'] == 'sphere':
            cells = [i for i in occupied if grid.distanceCalc(aim, i) * 5 <= spec['radius']]
        else:
            cells = area(actor, grid, spec, aim)
        targets = victims(actor, grid, spec, cells)
        if not targets:
            continue
        score = 0
        for t in targets:
            value = sum(rules.adjusted(t, parts).values())
            if spec.get('execute') and t.health <= spec['execute']:
                value = t.health
            if spec.get('condition') and not rules.immune(t, spec['condition']):
                value += 12
            score += value * (-1 if t in allies else 1)
        if spec.get('heal'):
            score += min(actor.maxHealth - actor.health, sum(v for v, _ in rules.roll_parts(spec['heal'], grid, average=True)))
        score *= spec.get('repeat', 1) * spec.get('points', 1)
        if score > best[0]:
            best = score, grid._coord_list[aim], [grid._coord_list[get_actor_anchor_index(t, grid)] for t in targets]
    if best[1] is not None and 'replace' in spec:
        weapon = next(w for w in actor.weaponList if w.name == spec['replace'])
        if any(actor_to_actor_distance(actor, t, grid) * 5 <= weapon.range for t in enemies):
            bonus = sum(v for v, _ in rules.weapon_parts(weapon, grid, average=True))
            return best[0] + bonus * spec['attacks'], best[1], best[2]
    return best


def targets_for(actor, grid, spec, coord):
    return victims(actor, grid, spec, area(actor, grid, spec, grid._coord_idx.get(coord)))


def impact_points(actor, grid, spec, coord):
    # A volley uses separate centers. Aim the remaining shots at nearby legal
    # cells, preferring those with enemies and avoiding allies.
    yield coord
    if spec.get('points', 1) <= 1:
        return
    origin = grid._coord_idx[coord]
    allies = grid.party if actor in grid.party else grid.enemy
    nearby = [i for i in range(len(grid._coord_list)) if 0 < grid.distanceCalc(origin, i) <= 2]
    candidates = []
    for i in nearby:
        cells = area(actor, grid, spec, i)
        if cells:
            score = sum(-1 if t in allies else 1 for t in victims(actor, grid, spec, cells))
            candidates.append((score, i))
    for _, i in sorted(candidates, reverse=True)[:spec['points'] - 1]:
        yield grid._coord_list[i]


def resolve(actor, grid, name, coord):
    from engine.combat import takeDmg
    spec = actor.specialActions[name]
    targets = targets_for(actor, grid, spec, coord)
    if not targets or not rules.spend(actor, name):
        return False
    safe_log(f'{actor.name} uses {name}', grid)
    if spec.get('heal'):
        allies = grid.party if actor in grid.party else grid.enemy
        eligible = [t for t in allies if t.alive and actor_to_actor_distance(actor, t, grid) * 5 <= spec['radius']]
        recipient = max(eligible, key=lambda t: t.maxHealth - t.health, default=actor)
        heal(recipient, sum(v for v, _ in rules.roll_parts(spec['heal'], grid)), grid)
    for point in list(impact_points(actor, grid, spec, coord)) * spec.get('repeat', 1):
        targets = targets_for(actor, grid, spec, point)
        parts = rules.roll_parts(spec.get('damage', []), grid)
        for target in targets:
            if not target.alive:
                continue
            failed = rollSave(target, spec['save'], spec['dc'], grid, magical=spec.get('magical', False))
            if failed and target.health <= spec.get('execute', -1):
                takeDmg(actor, target, target.health, grid)
            elif failed or spec.get('half'):
                damage = sum(rules.adjusted(target, parts, half=not failed).values())
                if damage:
                    takeDmg(actor, target, damage, grid)
            effect = spec.get('condition' if failed else 'successCondition')
            if target.alive and effect:
                rules.apply_condition(target, effect, grid)
    if actor.alive and 'replace' in spec:
        from engine.combat import weaponAttack
        weapon = next(w for w in actor.weaponList if w.name == spec['replace'])
        enemies = grid.enemy if actor in grid.party else grid.party
        nearby = [t for t in enemies if t.alive and actor_to_actor_distance(actor, t, grid) * 5 <= weapon.range]
        if nearby:
            weaponAttack(actor, nearby, weapon, grid, count=spec['attacks'])
    return True


def heal(actor, amount, grid):
    if actor.alive and amount > 0:
        restored = min(amount, actor.maxHealth - actor.health)
        actor.health += restored
        safe_log(f'{actor.name} regains {restored} HP', grid)


def weapon_hit(actor, target, weapon, grid, critical, *, own_turn=True):
    """Resolve all components as a single hit for concentration and death saves."""
    from engine.combat import takeDmg
    parts = rules.weapon_parts(weapon, grid, critical)
    rider = getattr(weapon, 'onHit', None) or {}
    if rider.get('targetType') and getattr(target, 'creatureType', '') != rider['targetType']:
        rider = {}
    if rider.get('firstHit'):
        if not own_turn or weapon.name in actor.firstHits:
            rider = {}
        else:
            actor.firstHits.add(weapon.name)
    if rider.get('noDamage'):
        parts = []
    if rider.get('wound') in getattr(target, 'wounds', {}):
        rider = {}
    failed = not rider.get('save') or rollSave(target, rider['save'], rider['dc'], grid)
    extra = rules.roll_parts(rider.get('damage', []), grid, critical=critical and not rider.get('save'))
    if failed:
        parts.extend(extra)
    elif rider.get('half'):
        parts.extend((v // 2, kind) for v, kind in extra)
    totals = rules.adjusted(target, parts, weapon=weapon)
    damage = sum(totals.values())
    if damage:
        takeDmg(actor, target, damage, grid)
    if not failed:
        return
    if rider.get('executeOnKill') and target.health <= 0:
        target.alive = 0
    if rider.get('drain'):
        if not hasattr(target, 'undrainedHealth'):
            target.undrainedHealth = target.maxHealth
        amount = totals.get(rider['drain'], 0)
        target.maxHealth = max(0, target.maxHealth - amount)
        if not target.maxHealth:
            target.alive = 0
        heal(actor, amount, grid)
    if rider.get('heal'):
        heal(actor, sum(v for v, _ in rules.roll_parts(rider['heal'], grid)), grid)
    if rider.get('wound') and target.alive:
        if not hasattr(target, 'wounds'):
            target.wounds = {}
        target.wounds[rider['wound']] = (actor, rider['bleed'], 10)
        safe_log(f"{target.name} suffers {rider['wound']}", grid)
    if rider.get('splash'):
        burst(actor, target, rider['splash'], grid)
    if rider.get('delayed'):
        actor.delayedHits.append((target, rider['delayed']))
    effect = rider.get('condition')
    if rider.get('randomConditions'):
        choices = rider['randomConditions']
        effect = choices[rollDice(1, len(choices), grid)[0] - 1]
    if target.alive and effect:
        rules.apply_condition(target, effect, grid)


def burst(actor, center, spec, grid):
    from engine.combat import takeDmg
    parts = rules.roll_parts(spec['damage'], grid)
    for target in grid.party + grid.enemy:
        if target.alive and actor_to_actor_distance(center, target, grid) * 5 <= spec['radius']:
            takeDmg(actor, target, sum(rules.adjusted(target, parts).values()), grid)


def delayed_hits(actor, grid):
    from engine.combat import takeDmg
    for center, spec in actor.delayedHits:
        if center.alive:
            burst(actor, center, spec, grid)
    actor.delayedHits.clear()
    for name, (source, dice, remaining) in list(actor.wounds.items()):
        if not actor.alive:
            break
        safe_log(f'{actor.name} suffers damage from {name}', grid)
        lost = sum(v for v, _ in rules.roll_parts([(dice, '')], grid))
        takeDmg(source, actor, lost, grid)
        if remaining == 1:
            del actor.wounds[name]
        else:
            actor.wounds[name] = source, dice, remaining - 1
