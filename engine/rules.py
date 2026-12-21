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
    actor.specialActions = {}
    for action in record.get('specialActions', []):
        name = action['name']
        if not name or name in weapons or name in actor.specialActions or name in actor.spells:
            raise ValueError(f'Duplicate action {name}')
        if action['shape'] not in ('cone', 'sphere', 'emanation', 'single'):
            raise ValueError(f'Invalid shape for {name}')
        if action.get('save') not in ABILITIES or action['dc'] <= 0:
            raise ValueError(f'Invalid saving throw for {name}')
        if action.get('range', 0) < 0 or (action['shape'] != 'single' and action['radius'] <= 0):
            raise ValueError(f'Invalid dimensions for {name}')
        if action['shape'] in ('single', 'sphere') and action.get('range', 0) <= 0:
            raise ValueError(f'Missing range for {name}')
        if any(type(action.get(k, 1)) is not int or action.get(k, 1) <= 0
               for k in ('points', 'repeat', 'attacks')):
            raise ValueError(f'Invalid action count for {name}')
        validate_damage(action.get('damage', []))
        validate_damage(action.get('heal', []), healing=True)
        if 'replace' in action and (action['replace'] not in weapons or 'attacks' not in action):
            raise ValueError(f'Unknown attack for {name}')
        if 'shared' in action and action['shared'] not in actor.specialActions:
            raise ValueError(f'Unknown shared resource for {name}')
        actor.specialActions[name] = action
    actor.limits = {}
    for name, entry in list(actor.specialActions.items()) + [(w.name, vars(w)) for w in actor.weaponList]:
        recharge, uses = entry.get('recharge'), entry.get('uses')
        if recharge is not None or uses is not None:
            if ((recharge is not None and (type(recharge) is not int or recharge not in range(1, 7)))
                    or (uses is not None and (type(uses) is not int or uses < 1))):
                raise ValueError(f'Invalid use limit for {name}')
            actor.limits[name] = (recharge, uses)
    reset_resources(actor)


def reset_resources(actor):
    if hasattr(actor, 'undrainedHealth'):
        actor.maxHealth = actor.undrainedHealth
        actor.health = actor.maxHealth
        del actor.undrainedHealth
    actor.cooldowns = set()
    actor.remainingUses = {k: uses for k, (_, uses) in getattr(actor, 'limits', {}).items()
                           if uses is not None}
    actor.timedEffects = {}
    actor.firstHits = set()
    actor.delayedHits = []
    actor.wounds = {}


def available(actor, name):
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
    actor.firstHits.clear()
    if not hasattr(actor, "wounds"):
        actor.wounds = {}
    for name in sorted(actor.cooldowns):
        minimum = actor.limits[name][0]
        if rollDice(1, 6, grid, f'Recharge {name}', actor.name)[0] >= minimum:
            actor.cooldowns.remove(name)
            safe_log(f'{actor.name} recharges {name}', grid)
    for effect, remaining in list(actor.timedEffects.items()):
        if remaining <= 0:
            del actor.timedEffects[effect]
            getattr(actor, 'active_conditions', set()).discard(effect)
        else:
            actor.timedEffects[effect] -= 1


def immune(actor, effect):
    return effect in getattr(actor, 'conditionImmunities', ())


def apply_condition(target, effect, grid):
    if not effect or immune(target, effect):
        return
    if not hasattr(target, 'timedEffects'):
        target.timedEffects = {}
    target.timedEffects[effect] = 1
    getattr(target, 'active_conditions', set()).add(effect)
    safe_log(f'{target.name} gains {effect}', grid)


def incapacitated(actor):
    return bool({'Stunned', 'Paralyzed', 'Incapacitated', 'Petrified'}
                & getattr(actor, 'timedEffects', {}).keys())


def movement(actor):
    effects = getattr(actor, 'timedEffects', {})
    if getattr(actor, 'restrained', []) or {'Restrained', 'Grappled', 'Frozen'} & effects.keys():
        return 0
    if 'Slowed' in effects or 'Prone' in effects:
        return actor.speed // 2
    return max(0, actor.speed - (10 if 'Speed -10' in effects else 0))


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
        if conditional == 'resist' or kind in getattr(target, 'damageResistances', ()):
            amount //= 2
        if kind in getattr(target, 'damageVulnerabilities', ()):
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
