"""Special actions share targeting, resource checks and resolution in both modes."""
from engine import rules, tactics, battlefield, lifecycle, environment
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
    if spec.get('sight') and not environment.sight_to(actor, grid._coord_list[aim], grid):
        return []
    radius = spec.get('radius', 0) // 5
    if shape == 'line':
        if origin == aim:
            return []
        # Project hex centers onto the aimed ray in doubled-height coordinates.
        from math import hypot, sqrt
        ox, oy = grid._coord_list[origin]
        ax, ay = grid._coord_list[aim]
        dx, dy = (ax - ox) * sqrt(3), ay - oy
        length = hypot(dx, dy)
        cells = []
        for i, (x, y) in enumerate(grid._coord_list):
            x, y = (x - ox) * sqrt(3), y - oy
            if (0 < x*dx + y*dy <= 2*radius*length
                    and abs(x*dy - y*dx) <= length*spec.get('width', 5)/5):
                cells.append(i)
        return cells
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
        if not target or not target.alive or target in targets or battlefield.covered(target):
            continue
        if target is actor and spec['shape'] != 'sphere':
            continue
        if spec.get('sight') and spec['shape'] == 'single' and not environment.sees(actor, target, grid):
            continue
        if spec.get('hearing') and not environment.can_hear(target, actor, grid):
            continue
        if spec.get('enemiesOnly') and target in allies:
            continue
        if getattr(target, 'creatureType', '') in spec.get('exclude', []):
            continue
        if spec.get('targetType') and getattr(target, 'creatureType', '') != spec['targetType']:
            continue
        if spec.get('requiresGrapple') and not rules.held_by(target, actor):
            continue
        targets.append(target)
    return targets


def suggest(actor, grid, spec):
    """Aim at occupied hexes and at midpoints that can catch grouped targets."""
    if spec.get('field'):
        return battlefield.suggest(actor, grid, spec)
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
                if grid.distanceCalc(origin, i) * 5 <= spec['range']
                and (not spec.get('sight') or environment.sight_to(actor, grid._coord_list[i], grid))]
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
    if spec.get('secondTarget'):
        first = grid.arrayCenters.get(coord)
        other = next((e for e in battlefield.enemies(actor, grid) if e is not first
                      and actor_to_actor_distance(actor, e, grid)*5 <= spec['range']), None)
        if other:
            yield grid._coord_list[get_actor_anchor_index(other, grid)]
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


def save_damage(target, parts, failed, half, ability):
    traits = getattr(target, 'traits', ())
    if half and ('Avoidance' in traits or (ability == 'Dexterity' and 'Evasion' in traits)):
        if not failed:
            return 0
        return sum(rules.adjusted(target, parts, half=True).values())
    return sum(rules.adjusted(target, parts, half=not failed).values()) if failed or half else 0


def drain(actor, target, amount, grid, restore=True):
    if not hasattr(target, 'undrainedHealth'):
        target.undrainedHealth = target.maxHealth
    target.maxHealth = max(0, target.maxHealth - amount)
    target.health = min(target.health, target.maxHealth)
    if not target.maxHealth:
        lifecycle.die(target, grid)
    if restore:
        heal(actor, amount, grid)


def resolve(actor, grid, name, coord):
    from engine.combat import takeDmg
    spec = actor.specialActions[name]
    if spec.get('field'):
        return battlefield.resolve(actor, grid, spec, coord)
    targets = targets_for(actor, grid, spec, coord)
    if not targets or not rules.spend(actor, name):
        return False
    safe_log(f'{actor.name} uses {name}', grid)
    if spec.get('bounce'):
        previous = targets[0]
        for _ in range(spec['bounce']):
            target = tactics.redirect(previous, grid)
            hit, critical, _ = tactics.attack(actor, target, grid, spec['attackMod'], False)
            if hit:
                parts = rules.roll_parts(spec['damage'], grid, critical=critical)
                amount = sum(rules.adjusted(target, parts).values())
                takeDmg(actor, target, amount, grid, attack=True, kinds={k for _, k in parts})
                if target.alive:
                    rules.apply_condition(target, spec['condition'], grid, actor)
            previous = next((e for e in battlefield.enemies(actor, grid) if e is not target
                             and actor_to_actor_distance(target, e, grid)*5 <= spec['range']), None)
            if not previous or not actor.alive:
                break
        return True
    if spec.get('resetBlight'):
        actor.inhales = 0
    if spec.get('leavesZone'):
        battlefield.add_zone(actor, grid, spec['leavesZone'], coord)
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
            # Preserve limited resistances for control, lethal effects and substantial damage.
            damage = save_damage(target, parts, True, spec.get('half'), spec['save'])
            resist = bool((spec.get('condition') and not rules.immune(target, spec['condition']))
                          or spec.get('push') or target.health <= spec.get('execute', -1)
                          or damage >= min(target.health, max(1, target.maxHealth // 8)))
            failed = rollSave(target, spec['save'], spec['dc'], grid,
                              magical=spec.get('magical', False), legendary=resist)
            if failed and target.health <= spec.get('execute', -1):
                takeDmg(actor, target, target.health, grid)
            elif failed or spec.get('half'):
                damage = save_damage(target, parts, failed, spec.get('half'), spec['save'])
                if damage:
                    takeDmg(actor, target, damage, grid, kinds={k for v, k in parts if v})
                    if failed and spec.get('drain'):
                        drain(actor, target, damage, grid, spec['drain'] == 'heal')
            if not target.alive and spec.get('raiseDead') and target.creatureType == 'humanoid':
                actor.pendingRaises.append((spec['raiseDead'], grid._coord_list[get_actor_anchor_index(target, grid)]))
            if failed and target.alive and spec.get('object'):
                center = grid._coord_list[get_actor_anchor_index(target, grid)]
                battlefield.make_object(actor, grid, spec['object'], center, target, damage)
            if failed and spec.get('splashRadius'):
                for other in grid.party + grid.enemy:
                    if (other.alive and other is not target and
                            actor_to_actor_distance(target, other, grid) * 5 <= spec['splashRadius']):
                        takeDmg(actor, other, sum(rules.adjusted(other, parts).values()), grid)
            if failed and target.alive and spec.get('push'):
                tactics.displace(actor, target, spec['push'], grid)
            effect = spec.get('condition' if failed else 'successCondition')
            if target.alive and effect and not spec.get('object', {}).get('bind'):
                rules.apply_condition(target, effect, grid, actor, spec)
    if actor.alive and 'replace' in spec:
        from engine.combat import weaponAttack
        weapon = next(w for w in actor.weaponList if w.name == spec['replace'])
        enemies = grid.enemy if actor in grid.party else grid.party
        nearby = [t for t in enemies if t.alive and actor_to_actor_distance(actor, t, grid) * 5 <= weapon.range]
        if nearby:
            weaponAttack(actor, nearby, weapon, grid, count=spec['attacks'])
    return True


def heal(actor, amount, grid):
    if (actor.alive and amount > 0 and not rules.has_effect_rule(actor, 'blockHealing')
            and not lifecycle.aura(actor, grid, 'suppress')):
        restored = min(amount, actor.maxHealth - actor.health)
        actor.health += restored
        safe_log(f'{actor.name} regains {restored} HP', grid)


def weapon_hit(actor, target, weapon, grid, critical, *, own_turn=True, advantage=False):
    """Resolve all components as a single hit for concentration and death saves."""
    from engine.combat import takeDmg
    parts = rules.weapon_parts(weapon, grid, critical)
    rider = getattr(weapon, 'onHit', None) or {}
    if own_turn and getattr(actor, 'leaped', False) and rider.get('leap'):
        rider = rider['leap']
        actor.leaped = False
    if advantage and rider.get('advantageDamage'):
        parts.extend(rules.roll_parts(rider['advantageDamage'], grid, critical=critical))
    if getattr(target, 'creatureType', '') in rider.get('exclude', ()):
        rider = {}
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
    damage = tactics.defend(target, sum(totals.values()), grid)
    if damage:
        takeDmg(actor, target, damage, grid, kinds={k for k, v in totals.items() if v}, critical=critical)
    if not failed:
        return
    if target.alive and rider.get('push'):
        tactics.displace(actor, target, rider['push'], grid)
    if rider.get('executeOnKill') and target.health <= 0:
        lifecycle.die(target, grid)
    if rider.get('drain'):
        drain(actor, target, min(damage, totals.get(rider['drain'], 0)), grid)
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
        obj = rider.get('object')
        if obj and battlefield.make_object(actor, grid, obj, grid._coord_list[get_actor_anchor_index(target, grid)], target):
            return
        rules.apply_condition(target, effect, grid, actor, rider)
        if not target.alive and rider.get('exhaustionBurst'):
            lifecycle.burst(target, grid, rider['exhaustionBurst'])
            lifecycle.die(target, grid)


def burst(actor, center, spec, grid):
    from engine.combat import takeDmg
    parts = rules.roll_parts(spec['damage'], grid)
    for target in grid.party + grid.enemy:
        if target.alive and actor_to_actor_distance(center, target, grid) * 5 <= spec['radius']:
            takeDmg(actor, target, sum(rules.adjusted(target, parts).values()), grid)


def delayed_hits(actor, grid):
    from engine.combat import takeDmg
    for effect, (spec, _) in list(getattr(actor, 'effectRules', {}).items()):
        if spec.get('ongoing') and actor.alive:
            parts = rules.roll_parts(spec['ongoing'], grid)
            takeDmg(actor.effectSources[effect], actor, sum(rules.adjusted(actor, parts).values()), grid,
                    kinds={k for v, k in parts if v})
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
