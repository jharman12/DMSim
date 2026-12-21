"""Encounter-wide passives and hit point transitions, independent of the UI."""
from engine import rules, environment
from engine.dice import rollDice, rollSave
from engine.size_utils import actor_to_actor_distance
from engine.utils import safe_log


def config(actor):
    return getattr(actor, 'encounterRules', {})


def reset(actor):
    actor.shieldHP = config(actor).get('shield', 0)
    actor.regenBlocked = actor.invoked = actor.council = False
    actor.inhales = 0
    actor.pendingRaises = []
    actor.lairBonus = 0
    actor.hidden = actor.escaped = False
    actor.fieldLocks = set()
    actor.deathHandled = actor.spentRelentless = False
    actor.mergedCount = 1
    actor.auraImmunity = set()


def creatures(grid):
    return [a for a in getattr(grid, 'party', []) + getattr(grid, 'enemy', [])
            if a.alive and not getattr(a, 'objectSpec', None)]


def aura_active(source, target, grid, spec):
    if not source.alive or source.health <= 0 or rules.incapacitated(source):
        return False
    if source is target and not spec.get('includeSelf'):
        return False
    if spec.get('allies') and (source in grid.party) != (target in grid.party):
        return False
    if spec.get('type') and getattr(target, 'creatureType', '') != spec['type']:
        return False
    return actor_to_actor_distance(source, target, grid) * 5 <= spec.get('radius', 99999)


def aura(target, grid, kind):
    for source in creatures(grid):
        spec = config(source).get('aura', {})
        if spec.get('kind') == kind and aura_active(source, target, grid, spec):
            return True
    return False


def pulse(source, target, grid, spec):
    from engine.combat import takeDmg
    from engine.special import save_damage
    from engine.battlefield import covered
    if not target.alive or covered(target):
        return
    failed = not spec.get('save') or rollSave(target, spec['save'], spec['dc'], grid)
    if not failed and spec.get('immuneOnSave'):
        if not hasattr(target, 'auraImmunity'):
            target.auraImmunity = set()
        target.auraImmunity.add(source)
    if failed or spec.get('half'):
        parts = spec.get('fixed') or rules.roll_parts(spec['damage'], grid)
        amount = save_damage(target, parts, failed, spec.get('half'), spec.get('save'))
        takeDmg(source, target, amount, grid, kinds={k for v, k in parts if v})
    if failed and target.alive:
        if spec.get('push'):
            from engine.tactics import displace
            displace(source, target, spec['push'], grid)
        rules.apply_condition(target, spec.get('condition'), grid, source, spec)


def burst(source, grid, spec):
    for target in creatures(grid):
        if target is source or (spec.get('enemiesOnly') and (source in grid.party) == (target in grid.party)):
            continue
        if actor_to_actor_distance(source, target, grid) * 5 <= spec['radius']:
            pulse(source, target, grid, spec)


def invocation(grid, *, shift=False):
    # A lone prince is a standalone encounter, not a council.
    for side in (grid.party, grid.enemy):
        princes = [a for a in side if config(a).get('prince') and a.alive]
        if len(princes) >= 2:
            for prince in princes:
                prince.council = True
        if not princes or not getattr(princes[0], 'council', False):
            continue
        current = next((a for a in princes if a.invoked), None)
        if current and not shift:
            continue
        number = (rollDice(1, 6, grid, 'Invocation of Blood')[0] + 1) // 2 if shift else 3
        selected = next((a for a in princes if config(a)['prince'] == number), current or princes[0])
        if selected is not current:
            if current:
                current.invoked = False
                current.legActions = max(0, current.legActions - 1)
            selected.invoked = True
            selected.legActions += 1
            safe_log(f'Invocation of Blood empowers {selected.name}', grid)


def start(actor, grid):
    from engine import battlefield, special
    grid.turnSerial = getattr(grid, 'turnSerial', 0) + 1
    invocation(grid)
    environment.start(actor, grid)
    if not actor.alive:
        return
    regen = config(actor).get('regeneration')
    if regen and not getattr(actor, 'regenBlocked', False) and (actor.health > 0 or regen.get('atZero')):
        special.heal(actor, regen['hp'], grid)
    actor.regenBlocked = False
    if actor.health <= 0 and not actor.is_player:
        die(actor, grid)
        return
    battlefield.start(actor, grid)
    for source in creatures(grid):
        spec = config(source).get('aura', {})
        if (spec.get('kind') == 'start' and source not in getattr(actor, 'auraImmunity', ())
                and aura_active(source, actor, grid, spec)):
            if spec.get('condition') and rules.immune(actor, spec['condition']) and not spec['damage']:
                continue
            if spec.get('blight') and source.inhales:
                if source.inhales >= 2:
                    continue
                spec = dict(spec, damage=[['3d6', 'Poison']])
            pulse(source, actor, grid, spec)
    if aura(actor, grid, 'bravery'):
        for effect in ('Charmed', 'Frightened'):
            rules.clear(actor, effect)


def finish(actor, grid):
    from engine import battlefield
    if not actor.alive:
        return
    spec = config(actor).get('aura', {})
    if spec.get('kind') == 'end' and not rules.incapacitated(actor):
        burst(actor, grid, spec)
    if config(actor).get('prince') == 3:
        invocation(grid, shift=True)
    battlefield.finish(actor, grid)
    if actor.alive:
        environment.finish(actor, grid)


def absorb(target, dmg, grid, kinds):
    regen = config(target).get('regeneration', {})
    if dmg > 0 and set(regen.get('blockedBy', ())).intersection(kinds):
        target.regenBlocked = True
    if getattr(target, 'shieldHP', 0) and dmg > 0:
        absorbed = min(dmg, target.shieldHP)
        target.shieldHP -= absorbed
        safe_log(f'{target.name} absorbs {absorbed} with Mana Shield ({target.shieldHP} left)', grid)
        return dmg - absorbed
    return dmg


def zero(target, grid, dmg, kinds, critical):
    if dmg <= config(target).get('relentless', 0) and not getattr(target, 'spentRelentless', False):
        target.spentRelentless = True
        target.health = 1
        safe_log(f'{target.name} survives with Relentless', grid)
        return
    if config(target).get('fortitude') and not critical and 'Radiant' not in kinds:
        if not rollSave(target, 'Constitution', 5 + dmg, grid):
            target.health = 1
            safe_log(f'{target.name} survives with Undead Fortitude', grid)
            return
    from copy import deepcopy
    phase = config(target).get('nextPhase')
    if phase and phase in getattr(target, 'templates', {}):
        # Keep the same actor, initiative entry, conditions, location and spent actions.
        new = deepcopy(target.templates[phase])
        for key in ('weaponList', 'multiAttack', 'specialActions', 'attackSequences', 'limits',
                    'remainingUses', 'cooldowns', 'bonuses', 'reactions', 'encounterRules',
                    'health', 'maxHealth', 'maxLegRes', 'legRes', 'spells', 'initSpells'):
            setattr(target, key, getattr(new, key))
        target.phaseName = phase
        target.fieldLocks.clear()
        safe_log(f'{target.name} changes to {phase} with {target.health} HP', grid)
        return
    if config(target).get('regeneration', {}).get('atZero') and not target.regenBlocked:
        target.health = 0
        return
    if (environment.profile(target).get('shadowEscape') and not environment.sunny(target, grid)
            and not environment.on(target, grid, 'Running water')):
        target.escaped = True
        safe_log(f'{target.name} escapes to its resting place', grid)
    die(target, grid)


def die(target, grid):
    from engine import battlefield
    target.alive = 0
    if getattr(target, 'deathHandled', False):
        return
    target.deathHandled = True
    spec = config(target)
    if getattr(target, 'creatureType', '') == 'humanoid' and any(
            config(a).get('raiseSpirit') for a in creatures(grid)):
        from engine.size_utils import get_actor_anchor
        if not hasattr(grid, 'remains'):
            grid.remains = []
        grid.remains.append((get_actor_anchor(target, grid), target))
    if spec.get('bloat'):
        for victim in creatures(grid):
            if getattr(victim, 'effectSources', {}).get('Exhaustion') is target:
                rules.clear(victim, 'Exhaustion')
                victim.exhaustion = 0
    if spec.get('prince') and getattr(target, 'invoked', False):
        target.invoked = False
        invocation(grid)
    if spec.get('deathBurst'):
        burst(target, grid, spec['deathBurst'])
    if spec.get('eject'):
        battlefield.summon(target, grid, spec['eject'], target, 10, label='Sneed')
    battlefield.unlink(target, grid)
