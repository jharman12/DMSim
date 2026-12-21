"""Shared combat rules for catalog metadata. No UI or encounter-loop dependencies."""
import re
from collections import defaultdict

from engine.dice import rollDice
from engine.utils import safe_log

ABILITIES = ('Strength', 'Dexterity', 'Constitution', 'Intelligence', 'Wisdom', 'Charisma')
DAMAGE_TYPES = ('Acid', 'Bludgeoning', 'Cold', 'Fire', 'Force', 'Lightning', 'Necrotic',
                'Piercing', 'Poison', 'Psychic', 'Radiant', 'Slashing', 'Thunder')
DICE = re.compile(r'(\d+)d(\d+)([+-]\d+)?')


WEAPON_TYPES = {
    'shortsword': 'Piercing', 'shortbow': 'Piercing', 'longbow': 'Piercing',
    'dagger': 'Piercing', 'dart': 'Piercing', 'rapier': 'Piercing',
    'longsword': 'Slashing', 'greatsword': 'Slashing', 'greataxe': 'Slashing',
    'quarterstaff': 'Bludgeoning', 'mace': 'Bludgeoning', 'warhammer': 'Bludgeoning',
    'psychic blades': 'Psychic',
}


def player_damage_type(weapon):
    return weapon.get('damageType', WEAPON_TYPES.get(weapon['name'].casefold(), ''))


CLASS_SAVES = {
    'Barbarian': ('Strength', 'Constitution'), 'Fighter': ('Strength', 'Constitution'),
    'Bard': ('Dexterity', 'Charisma'), 'Rogue': ('Dexterity', 'Intelligence'),
    'Ranger': ('Strength', 'Dexterity'), 'Monk': ('Strength', 'Dexterity'),
    'Paladin': ('Wisdom', 'Charisma'), 'Cleric': ('Wisdom', 'Charisma'),
    'Warlock': ('Wisdom', 'Charisma'), 'Sorcerer': ('Constitution', 'Charisma'),
    'Druid': ('Intelligence', 'Wisdom'), 'Wizard': ('Intelligence', 'Wisdom'),
    'Artificer': ('Constitution', 'Intelligence'),
}


def configure(actor, record):
    actor.environmentTraits = dict(record.get('environmentTraits', {}), walk=actor.speed)
    for key in ('fly', 'climb', 'burrow', 'swim', 'darkvision', 'blindsight', 'truesight',
                'sunDamage', 'waterDamage', 'lamp'):
        if type(actor.environmentTraits.get(key, 0)) is not int or actor.environmentTraits.get(key, 0) < 0:
            raise ValueError(f'Invalid {key}')
    actor.creatureType = record.get('type', 'humanoid' if actor.is_player else '')
    for key in ('damageResistances', 'damageImmunities', 'damageVulnerabilities',
                'conditionImmunities', 'saveProficiencies'):
        values = record.get(key, [])
        if not isinstance(values, list) or not all(isinstance(x, str) for x in values):
            raise ValueError(f'Invalid {key}')
        setattr(actor, key, set(values))
    if actor.is_player and 'saveProficiencies' not in record:
        # Older characters store the classes in creation order.
        start = record.get('startingClass', next(iter(actor.classes), ''))
        actor.saveProficiencies = set(CLASS_SAVES.get(start, ()))
    actor.saveBonuses = {k: int(v) for k, v in record.get('saveBonuses', {}).items()}
    actor.physicalDefense = record.get('physicalDefense', {})
    if actor.physicalDefense and actor.physicalDefense.get('mode') not in ('immune', 'resist'):
        raise ValueError('Invalid physical defense')
    actor.magicResistance = bool(record.get('magicResistance'))
    actor.attackSequences = record.get('attackSequences', {})
    weapons = {w.name for w in actor.weaponList}
    for name, seq in actor.attackSequences.items():
        if name not in weapons or not isinstance(seq, list) or not seq or not set(seq) <= weapons:
            raise ValueError(f'Invalid attack sequence for {name}')
    actor.encounterRules = record.get('encounterRules', {})
    if not isinstance(actor.encounterRules, dict):
        raise ValueError('Invalid encounter rules')
    if actor.encounterRules.get('shield', 0) < 0:
        raise ValueError('Invalid shield HP')
    if not set(actor.encounterRules.get('shieldWeapons', {})) <= weapons:
        raise ValueError('Unknown shield-dependent weapon')
    for key in ('aura', 'deathBurst', 'flood'):
        field = actor.encounterRules.get(key, {})
        validate_damage(field.get('damage', []))
        if 'save' in field and (field['save'] not in ABILITIES or field.get('dc', 0) < 1):
            raise ValueError(f'Invalid {key} save')
    actor.specialActions = {}
    for action in record.get('specialActions', []):
        name = action['name']
        if not name or name in weapons or name in actor.specialActions or name in actor.spells:
            raise ValueError(f'Duplicate action {name}')
        if action['shape'] not in ('cone', 'sphere', 'emanation', 'single', 'line'):
            raise ValueError(f'Invalid shape for {name}')
        if action.get('field'):
            if not (action.get('create') or action.get('zone')):
                raise ValueError(f'Missing field effect for {name}')
        elif not action.get('bounce') and (action.get('save') not in ABILITIES or action['dc'] <= 0):
            raise ValueError(f'Invalid saving throw for {name}')
        if action.get('range', 0) < 0 or (action['shape'] != 'single' and action['radius'] <= 0):
            raise ValueError(f'Invalid dimensions for {name}')
        if action['shape'] in ('single', 'sphere') and action.get('range', 0) <= 0:
            raise ValueError(f'Missing range for {name}')
        if any(type(action.get(k, 1)) is not int or action.get(k, 1) <= 0
               for k in ('points', 'repeat', 'attacks')):
            raise ValueError(f'Invalid action count for {name}')
        for key in ('zone', 'leavesZone', 'create', 'object'):
            field = action.get(key)
            if not field:
                continue
            if not field.get('name'):
                raise ValueError(f'Missing {key} name for {name}')
            if key in ('zone', 'leavesZone') and field.get('radius', 0) < 1:
                raise ValueError(f'Invalid zone radius for {name}')
            if key in ('create', 'object') and not field.get('echo') and (
                    field.get('ac', 0) < 1 or field.get('hp', field.get('height', 0)) < 1):
                raise ValueError(f'Invalid object for {name}')
            validate_damage(field.get('damage', []))
            validate_damage(field.get('ongoing', []))
        validate_damage(action.get('damage', []))
        validate_damage(action.get('heal', []), healing=True)
        if 'replace' in action and (action['replace'] not in weapons or 'attacks' not in action):
            raise ValueError(f'Unknown attack for {name}')
        if 'shared' in action and action['shared'] not in actor.specialActions:
            raise ValueError(f'Unknown shared resource for {name}')
        actor.specialActions[name] = action
    actor.traits = set(record.get('combatTraits', []))
    actor.reactions = record.get('reactions', [])
    actor.bonuses = record.get('bonusActions', [])
    actor.legendaryOptions = record.get('legendaryOptions', [])
    actor.limits = {}
    for spec in actor.specialActions.values():
        if spec.get('timing', 'action') not in ('action', 'bonus_action', 'legendary'):
            raise ValueError('Invalid action timing')
    for spec in actor.legendaryOptions + list(actor.specialActions.values()):
        if spec.get('cost', 1) < 1:
            raise ValueError('Invalid action cost')
    options = actor.reactions + actor.bonuses + actor.legendaryOptions
    for spec in options:
        valid = (('parry', 'counter', 'jinx', 'reduce', 'shield', 'halve', 'reach', 'counterspell', 'redirect')
                 if spec in actor.reactions else ('charge', 'teleport', 'aim', 'disengage', 'barrier', 'repair', 'inhale', 'hide'))
        if not spec['name'] or spec['kind'] not in valid:
            raise ValueError('Invalid reactive or bonus action')
        required = {'parry': 'ac', 'counter': 'ac', 'jinx': 'dc', 'counterspell': 'dc',
                    'reach': 'range', 'teleport': 'range', 'shield': 'hp', 'barrier': 'hp'}
        key = required.get(spec['kind'])
        if key and spec.get(key, 0) <= 0:
            raise ValueError(f'Missing {key} for {spec["name"]}')
        validate_damage(spec.get('damage', []))
    entries = list(actor.specialActions.items()) + [(w.name, vars(w)) for w in actor.weaponList]
    for name, entry in entries + [(s['name'], s) for s in options]:
        recharge, uses = entry.get('recharge'), entry.get('uses')
        if recharge is not None or uses is not None:
            if ((recharge is not None and (type(recharge) is not int or recharge not in range(1, 7)))
                    or (uses is not None and (type(uses) is not int or uses < 1))):
                raise ValueError(f'Invalid use limit for {name}')
            actor.limits[name] = (recharge, uses)
    reset_resources(actor)


def reset_resources(actor):
    from engine.lifecycle import reset
    reset(actor)
    if hasattr(actor, 'undrainedHealth'):
        actor.maxHealth = actor.undrainedHealth
        actor.health = actor.maxHealth
        del actor.undrainedHealth
    actor.cooldowns = set()
    actor.remainingUses = {k: uses for k, (_, uses) in getattr(actor, 'limits', {}).items()
                           if uses is not None}
    actor.timedEffects = {}
    actor.active_conditions = set()
    actor.restrained = []
    actor.concentration_spell = None
    actor.effectRules = {}
    actor.turnNumber = 0
    actor.effectSources = {}
    actor.repeatSaves = {}
    actor.escape = None
    actor.tempHP = actor.exhaustion = 0
    actor.reaction = 1
    actor.disengaged = actor.aimed = actor.stood = actor.leaped = False
    actor.legendaryUsed = set()
    actor.hasAction = actor.hasBonusAction = True
    actor.castLevelled = actor.castBonusSpell = False
    actor.firstHits = set()
    actor.delayedHits = []
    actor.wounds = {}


def available(actor, name):
    cfg = getattr(actor, 'encounterRules', {})
    if getattr(actor, 'specialActions', {}).get(name, {}).get('bloodied') and actor.health * 2 > actor.maxHealth:
        return False
    if name in getattr(actor, 'fieldLocks', ()):
        return False
    if name in cfg.get('shieldWeapons', {}) and bool(actor.shieldHP) != cfg['shieldWeapons'][name]:
        return False
    if getattr(actor, 'specialActions', {}).get(name, {}).get('resetBlight') and actor.inhales < 2:
        return False
    if getattr(actor, 'inhales', 0) >= 2 and any(b['name'] == name and b['kind'] == 'inhale' for b in actor.bonuses):
        return False
    name = getattr(actor, 'specialActions', {}).get(name, {}).get('shared', name)
    return (name not in getattr(actor, 'cooldowns', ())
            and getattr(actor, 'remainingUses', {}).get(name, 1) > 0)


def spend(actor, name):
    if not available(actor, name):
        return False
    name = getattr(actor, 'specialActions', {}).get(name, {}).get('shared', name)
    if name in getattr(actor, 'limits', {}):
        recharge, uses = actor.limits[name]
        if recharge:
            actor.cooldowns.add(name)
        if uses is not None:
            actor.remainingUses[name] -= 1
    return True


def start_turn(actor, grid):
    # Called once on initiative entry, never when rebuilding a saved action menu.
    if not hasattr(actor, 'cooldowns'):
        reset_resources(actor)
    actor.turnSpeed = getattr(actor, 'speed', 0)
    actor.movementSpent = 0
    actor.movedThisTurn = False
    actor.turnNumber = getattr(actor, 'turnNumber', 0) + 1
    expire_source_effects(actor, grid, 'start')
    actor.firstHits.clear()
    actor.hasAction = actor.hasBonusAction = True
    actor.castLevelled = actor.castBonusSpell = False
    actor.reaction = 1
    actor.disengaged = actor.aimed = actor.stood = actor.leaped = False
    actor.legActions = (getattr(actor, 'maxLegActions', 0) + int(getattr(actor, 'invoked', False))
                        + getattr(actor, 'lairBonus', 0))
    actor.legendaryUsed = set()
    if not hasattr(actor, "wounds"):
        actor.wounds = {}
    for name in sorted(actor.cooldowns):
        minimum = actor.limits[name][0]
        if rollDice(1, 6, grid, f'Recharge {name}', actor.name)[0] >= minimum:
            actor.cooldowns.remove(name)
            safe_log(f'{actor.name} recharges {name}', grid)
    for effect, remaining in list(actor.timedEffects.items()):
        if remaining is None:
            continue
        if remaining <= 0:
            clear(actor, effect)
        else:
            actor.timedEffects[effect] -= 1
    if 'Prone' in actor.timedEffects and movement(actor) and not incapacitated(actor):
        clear(actor, 'Prone')
        actor.stood = True
        safe_log(f'{actor.name} stands up', grid)


def immune(actor, effect):
    return effect in getattr(actor, 'conditionImmunities', ())


def clear(actor, effect):
    getattr(actor, 'timedEffects', {}).pop(effect, None)
    getattr(actor, 'active_conditions', set()).discard(effect)
    getattr(actor, 'effectSources', {}).pop(effect, None)
    getattr(actor, 'repeatSaves', {}).pop(effect, None)
    getattr(actor, 'effectRules', {}).pop(effect, None)
    if getattr(actor, 'escape', None) and actor.escape[0] == effect:
        actor.escape = None


def apply_condition(target, effect, grid, source=None, spec=None):
    from engine.lifecycle import aura
    if effect in ('Charmed', 'Frightened') and aura(target, grid, 'bravery'):
        return
    if not effect or immune(target, effect) or getattr(target, 'objectSpec', None):
        return
    spec = spec or {}
    if not hasattr(target, 'effectSources'):
        target.effectSources, target.repeatSaves = {}, {}
    if not hasattr(target, 'effectRules'):
        target.effectRules = {}
    if not hasattr(target, 'timedEffects'):
        target.timedEffects = {}
    if effect == 'Exhaustion':
        target.exhaustion = getattr(target, 'exhaustion', 0) + 1
        if target.exhaustion >= 6:
            target.alive = 0
    if spec.get('grapple'):
        from engine.size_utils import get_size_cat
        if immune(target, 'Grappled') or get_size_cat(target) in spec.get('excludeSizes', []):
            return
        held = [a for a in grid.enemy + grid.party if held_by(a, source)]
        if target not in held and len(held) >= spec.get('capacity', 1):
            return
    clear(target, effect)
    if spec.get('escape'):
        target.escape = (effect, spec['escape'], spec.get('grapple', 0))
    if spec.get('repeatSave'):
        target.repeatSaves[effect] = (spec['save'], spec['dc'], spec.get('magical', False))
    target.timedEffects[effect] = 10 if spec.get('repeatSave') else 1
    if spec.get('escape') or effect in ('Exhaustion', 'Prone', 'Slimed', 'Burning'):
        target.timedEffects[effect] = None
    target.effectSources[effect] = source
    target.effectRules[effect] = (spec, getattr(source, 'turnNumber', 0))
    if spec.get('expires'):
        target.timedEffects[effect] = None
    getattr(target, 'active_conditions', set()).add(effect)
    safe_log(f'{target.name} gains {effect}', grid)
    if incapacitated(target):
        release_grapples(grid)


def held_by(target, source):
    escape = getattr(target, 'escape', None)
    return bool(escape and escape[2] and target.effectSources.get(escape[0]) is source)


def release_grapples(grid):
    from engine.size_utils import actor_to_actor_distance
    for target in getattr(grid, 'enemy', []) + getattr(grid, 'party', []):
        escape = getattr(target, 'escape', None)
        if escape and escape[2]:
            source = target.effectSources.get(escape[0])
            if (not source or not source.alive or source.health <= 0 or incapacitated(source)
                    or actor_to_actor_distance(source, target, grid) * 5 > escape[2]):
                clear(target, escape[0])


def expire_source_effects(actor, grid, when):
    for target in getattr(grid, 'party', []) + getattr(grid, 'enemy', []):
        for effect, (spec, turn) in list(getattr(target, 'effectRules', {}).items()):
            if (spec.get('expires') == when and target.effectSources.get(effect) is actor
                    and (not actor.alive or turn < getattr(actor, 'turnNumber', 0))):
                clear(target, effect)


def has_effect_rule(actor, key):
    return any(spec.get(key) for spec, _ in getattr(actor, 'effectRules', {}).values())


def end_turn(actor, grid):
    from engine.dice import rollSave
    from engine.lifecycle import finish
    finish(actor, grid)
    expire_source_effects(actor, grid, 'end')
    for effect, (ability, dc, magical) in list(getattr(actor, 'repeatSaves', {}).items()):
        spec, _ = actor.effectRules[effect]
        source = actor.effectSources[effect]
        if actor.alive and not rollSave(actor, ability, dc, grid, magical=magical):
            clear(actor, effect)
            safe_log(f'{actor.name} recovers from {effect}', grid)
        if spec.get('spawnOnEnd') and (effect not in actor.timedEffects or actor.timedEffects[effect] == 0):
            from engine.battlefield import summon
            if source.alive:
                summon(source, grid, spec['spawnOnEnd'], actor, 5)
    for effect, remaining in list(getattr(actor, 'timedEffects', {}).items()):
        if remaining == 0:
            spec, _ = getattr(actor, 'effectRules', {}).get(effect, ({}, None))
            if spec.get('onExpire'):
                from engine.special import burst
                burst(actor.effectSources[effect], actor, spec['onExpire'], grid)
            clear(actor, effect)
    actor.disengaged = actor.aimed = actor.leaped = False


def incapacitated(actor):
    return bool({'Stunned', 'Paralyzed', 'Incapacitated', 'Petrified', 'Unconscious'}
                & getattr(actor, 'timedEffects', {}).keys())


def movement(actor):
    effects = getattr(actor, 'timedEffects', {})
    if incapacitated(actor) or getattr(actor, 'restrained', []) or {'Restrained', 'Grappled', 'Frozen'} & effects.keys():
        return 0
    if has_effect_rule(actor, 'oneActivity') and not getattr(actor, 'hasAction', True):
        return 0
    base = getattr(actor, 'turnSpeed', actor.speed)
    penalty = (10 if 'Speed -10' in effects else 0) + 5 * getattr(actor, 'exhaustion', 0)
    if getattr(actor, 'stood', False) or 'Slowed' in effects or 'Prone' in effects:
        penalty += base / 2
    return max(0, actor.speed - penalty - getattr(actor, 'movementSpent', 0))


def validate_damage(parts, healing=False):
    for dice, kind in parts:
        match = DICE.fullmatch(dice)
        if not match or not all(int(x) > 0 for x in match.groups()[:2]) or kind not in (('Healing',) if healing else DAMAGE_TYPES):
            raise ValueError(f'Invalid damage {dice} {kind}')


def roll_parts(parts, grid, *, critical=False, average=False):
    result = []
    for dice, kind in parts:
        count, sides, bonus = DICE.fullmatch(dice).groups()
        n, d = int(count) * (2 if critical else 1), int(sides)
        value = n * (d + 1) / 2 if average else sum(rollDice(n, d, grid))
        result.append((value + int(bonus or 0), kind))
    return result


def adjusted(target, parts, half=False, weapon=None):
    """Combine like damage types before rounding. Return a breakdown for drain effects."""
    totals = defaultdict(int)
    for amount, kind in parts:
        totals[kind] += amount
    for kind, amount in totals.items():
        amount = max(0, amount)
        if half:
            amount //= 2
        defense = getattr(target, 'physicalDefense', {})
        material = getattr(weapon, 'material', '')
        conditional = None
        if (weapon is not None and kind in defense.get('types', ())
                and material not in ('Magical', defense.get('bypass'))):
            conditional = defense['mode']
        if conditional == 'immune' or kind in getattr(target, 'damageImmunities', ()):
            amount = 0
        if (conditional == 'resist' or kind in getattr(target, 'damageResistances', ())
                or 'Petrified' in getattr(target, 'timedEffects', {})):
            amount //= 2
        if getattr(target, 'invoked', False) or kind in getattr(target, 'damageVulnerabilities', ()):
            amount *= 2
        totals[kind] = amount
    return totals


def spell_parts(spell, grid):
    types = spell.get('damageTypes', [])
    results = []
    for i, expression in enumerate(spell.get('dice', [])):
        match = re.search(r'(\d+)d(\d+)', expression)
        if match:
            kind = types[i] if i < len(types) else spell['effect']
            results.append((sum(rollDice(int(match[1]), int(match[2]), grid)), kind))
    return results


def sequence(actor, weapon):
    names = getattr(actor, 'attackSequences', {}).get(weapon.name)
    if names:
        lookup = {w.name: w for w in actor.weaponList}
        return [lookup[n] for n in names]
    return [weapon] * int(actor.multiAttack.get(weapon.name, 1))


def weapon_parts(weapon, grid, critical=False, average=False, roller=rollDice):
    types = getattr(weapon, 'damageTypes', ()) or ()
    result = []
    for i, (n, d) in enumerate(zip(weapon.diceCount, weapon.diceType)):
        n, d = int(n), int(d)
        value = n * (d + 1) / 2 if average else sum(roller(n, d, grid))
        if critical:
            value += sum(roller(n, d, grid))
        result.append((value + (weapon.dmgMod if i == 0 else 0), types[i] if i < len(types) else ''))
    return result
