"""Combat hooks for Oath of the Ebon Blade (chapter 1, pages 5-10)."""

from types import SimpleNamespace

from engine import features as f
from engine.persistent import end_concentration
from engine.size_utils import get_actor_anchor, get_size_cat
from engine.utils import safe_log

SUMMON = "Summon Undead"
UNHOLY = "Summon Undead (Unholy)"
LIGHT = "Light weapon attack"
FLIGHT = "Draconic Flight"
SHOVE = "Natural Weaponry: Shove"


def attach_steeds(team):
    from engine.steeds import attach

    attach(team)


def follow(actor, grid):
    if getattr(actor, "steed", None):
        from engine.steeds import follow_rider

        follow_rider(actor, grid)


def life_bond(actor, grid, actual):
    mount = getattr(actor, "steed", None)
    if mount and mount.alive and actual > 0 and f.nearby(actor, mount, grid, 5):
        from engine.combat import takeHealing

        takeHealing(actor, mount, actual, grid)


def prepare(actor):
    if f.level(actor, "death_knight") >= 9:
        mod = actor.proficiency + f.stat(actor, "Charisma")
        actor.spells[SUMMON] = dict(
            source="Paladin",
            lvl=3,
            time="1 Action",
            duration="1 hour",
            range="90 ft",
            area="",
            dice=[""],
            attack="",
            effect="Summoning",
            save="",
            concentration="Y",
            dc=8 + mod,
            attack_mod=mod,
            combat="n",
        )
        actor.manual_spells.discard(SUMMON)


def dismiss(caster):
    spirit = getattr(caster, "undead_spirit", None)
    if spirit:
        spirit.health = 0
        spirit.alive = 0
        caster.undead_spirit = None


def sync(grid, initiative, totalList=None):
    """Register newly created actors after their caster in the existing order."""
    for spirit in f.units(grid):
        if not getattr(spirit, "is_undead_spirit", False) or spirit in initiative:
            continue
        owner = spirit.owner
        order = list(initiative.items())
        index = next((i + 1 for i, (a, _) in enumerate(order) if a is owner), len(order))
        order.insert(index, (spirit, initiative.get(owner, 0)))
        initiative.clear()
        initiative.update(order)
        if totalList is not None:
            totalList.append(spirit)
            viewer = getattr(grid, "graphicsViewer", None)
            if viewer and getattr(viewer, "encounter", None) is not None:
                viewer.loadFromEncounter(viewer.encounter)


def attempt(actor, weapon, reaction):
    if not reaction and f.level(actor, "death_knight.frost") and _light(weapon):
        actor.light_weapon = weapon


def _light(weapon):
    return weapon.attackType == "Melee" and any(
        part in weapon.name.lower()
        for part in ("dagger", "shortsword", "short sword", "scimitar", "handaxe", "light hammer", "sickle")
    )


def begin(actor, grid):
    if getattr(actor, "steed", None):
        from engine import steeds

        steeds.begin(actor, grid)
    actor.light_weapon = None
    actor.fly_speed = 30 if f.effect(actor, FLIGHT) else 0
    spirit = getattr(actor, "undead_spirit", None)
    if spirit:
        spirit.rounds_left -= 1
        if not spirit.alive or spirit.rounds_left <= 0:
            dismiss(actor)
            if getattr(getattr(actor, "concentration_spell", None), "spell_name", None) == SUMMON:
                end_concentration(actor, grid)


def end(actor, grid):
    if getattr(actor, "steed", None):
        from engine import steeds

        steeds.end(actor, grid)
    spirit = getattr(actor, "undead_spirit", None)
    if not spirit or not spirit.alive or not actor.alive or spirit.cc:
        return
    from engine.combat import weaponAttack
    from engine.size_utils import actor_to_actor_distance
    from engine.hero_classes import _visible

    enemies = grid.enemy if actor in grid.party else grid.party
    targets = [
        t
        for t in enemies
        if t.alive
        and t.health > 0
        and f.nearby(spirit, t, grid, 150)
        and _visible(get_actor_anchor(spirit, grid), get_actor_anchor(t, grid), grid)
    ]
    if targets:
        target = min(targets, key=lambda t: actor_to_actor_distance(spirit, t, grid))
        weaponAttack(spirit, [target], spirit.weaponList[0], grid)


def _offhand(actor):
    first = getattr(actor, "light_weapon", None)
    if first and first in actor.weaponList:
        return next((w for w in actor.weaponList if w is not first and _light(w)), None)


def _spell_hit(actor, target, grid, multiplier, name):
    from engine import combat

    spell = combat.spend_spell(actor, name)
    if not spell:
        return []
    actor.hasBonusAction = False
    if combat._interrupted(actor, grid, name, spell):
        return []
    if name == "Leeching Strike":
        combat.takeHealing(actor, actor, sum(f.rollDice(3, 4, grid)), grid, spell=True)
        return [(sum(f.rollDice(3 * multiplier, 8, grid)), "Necrotic")]
    dc = 8 + actor.proficiency + f.stat(actor, "Charisma")
    if f.rollSave(target, "Constitution", dc, grid):
        f.apply(target, "Poisoned", actor, 10, "target_end", dc)
    return [(sum(f.rollDice(2 * multiplier, 6, grid)), "Necrotic")]


def _rune_strike(actor, target, grid, multiplier):
    from engine import combat, hero_classes

    free = f.spend(actor, "Rune Strike")
    slot = 1
    if not free:
        slots = [int(k) for k, n in actor.spellSlots.items() if k != "0" and n > 0]
        if not slots or getattr(actor, "_slot_spent", False):
            return []
        slot = (max if actor.strategy in ("Aggressive", "All-in") else min)(slots)
        actor.spellSlots[str(slot)] -= 1
        actor._slot_spent = True
    actor.hasBonusAction = False
    if not free and combat._interrupted(actor, grid, "Rune Strike", {"lvl": slot}):
        return []
    n = slot + 1 + int(getattr(target, "creature_type", "") == "Celestial")
    amount = sum(f.rollDice(n * multiplier, 8, grid))
    bonus = [(amount, "Necrotic")]
    safe_log(f"{actor.name} uses Rune Strike ({amount} Necrotic).", grid)
    if not actor.rune_weapon or not actor.resources.get("Runic Power"):
        return bonus
    rune = hero_classes.runic_power(actor, target, grid)
    if rune == "blood" and actor.health < actor.maxHealth:
        f.spend(actor, "Runic Power")
        actor.pending_blood = amount
    elif rune == "unholy":
        f.spend(actor, "Runic Power")
        f.apply(target, "Unholy curse", actor, 2)
    elif rune == "frost":
        f.spend(actor, "Runic Power")
        frost = sum(f.rollDice(2, 6, grid))
        bonus.append((frost, "Cold"))
        for other in f.units(grid):
            if (
                other is not target
                and other.alive
                and other not in f.allies(actor, grid)
                and f.nearby(target, other, grid, 10)
            ):
                combat.takeDmg(actor, other, frost, grid, "Cold")
    return bonus


def on_strike(actor, target, weapon, grid, critical, reaction):
    turn = getattr(grid, "turn_serial", 0)
    if getattr(actor, "is_undead_spirit", False):
        if actor.mastery_bonus and getattr(actor, "mastery_turn", None) != turn:
            actor.mastery_turn = turn
            return [(actor.mastery_bonus, "Necrotic")]
        return []
    dk = f.level(actor, "death_knight")
    if not dk or weapon.attackType != "Melee":
        return []
    multiplier = 2 if critical else 1
    bonus = []
    if dk >= 11:
        bonus.append((sum(f.rollDice(multiplier, 8, grid)), "Necrotic"))
    if (
        actor.rune_weapon == weapon.name
        and f.level(actor, "death_knight.unholy")
        and getattr(actor, "unholy_turn", None) != turn
        and any(
            word in weapon.name.lower()
            for word in ("greatsword", "greataxe", "maul", "halber", "lance", "glaive", "pike")
        )
    ):
        actor.unholy_turn = turn
        bonus.append((max(1, f.stat(actor, "Charisma")), "Necrotic"))
    if getattr(actor, "light_attack", False):
        if actor.rune_weapon and f.level(actor, "death_knight.frost"):
            bonus.append((sum(f.rollDice(multiplier, 4, grid)), "Cold"))
        return bonus
    if dk < 2 or reaction or not actor.hasBonusAction:
        return bonus
    special = getattr(actor, "strike_option", None)
    if special in ("Leeching Strike", "Scourge Strike"):
        bonus.extend(_spell_hit(actor, target, grid, multiplier, special))
    elif actor.strategy != "Conservative":
        bonus.extend(_rune_strike(actor, target, grid, multiplier))
    return bonus


def target_rule(name):
    if name in (SUMMON, UNHOLY):
        return 90, "point"
    if name in (LIGHT, SHOVE):
        return 5, "enemy"
    if name == FLIGHT:
        return 0, "self"


def options(actor, grid):
    from engine.hero_classes import _mastery

    dk = f.level(actor, "death_knight")
    if not dk:
        return
    if actor.resources.get(FLIGHT) and not f.effect(actor, FLIGHT):
        yield FLIGHT, "bonus_action", 0
    if f.trained(actor, FLIGHT):
        yield SHOVE, "bonus_action", 2
    if _offhand(actor):
        yield LIGHT, "bonus_action", 8
    if (
        dk >= 9
        and SUMMON in actor.spells
        and not getattr(actor, "_slot_spent", False)
        and not getattr(actor, "active_form", None)
        and not f.effect(actor, "Rage")
        and not getattr(getattr(actor, "undead_spirit", None), "alive", False)
        and any(actor.spellSlots.get(str(k)) for k in range(3, 6))
    ):
        yield SUMMON, "action", 16
        if _mastery(actor, "unholy"):
            yield UNHOLY, "action", 32


def _summon(actor, grid, coord, improved):
    from engine import combat
    from engine.hero_classes import _invoke, _visible, MASTERY
    from model.monster import Monster
    from model.weapon import WeaponNew

    if not _visible(get_actor_anchor(actor, grid), coord, grid):
        return False
    slots = [k for k in range(3, 6) if actor.spellSlots.get(str(k))]
    if improved and not actor.resources.get(MASTERY):
        slots = [k for k in slots if k != 4 or actor.spellSlots["4"] >= 2]
    if not slots:
        return False
    level = max(slots) if actor.strategy in ("Aggressive", "All-in") else min(slots)
    actor.spellSlots[str(level)] -= 1
    actor._slot_spent = True
    if combat._interrupted(actor, grid, SUMMON, {"lvl": level}):
        return True
    if improved:
        _invoke(actor, MASTERY)
    else:
        end_concentration(actor, grid)
        actor.concentration_spell = SimpleNamespace(spell_name=SUMMON, effect="")
    # 2024 Undead Spirit, Skeletal form. Its command is automated after the caster.
    cha = f.stat(actor, "Charisma")
    bolt = WeaponNew("Grave Bolt", "Ranged", 150, actor.proficiency + cha, [4], [2], 3 + level)
    bolt.damage_type = "Necrotic"
    stats = dict(Strength=12, Dexterity=16, Constitution=15, Intelligence=4, Wisdom=10, Charisma=9)
    spirit = Monster(
        f"{actor.name} - Undead Spirit",
        11 + level,
        20 + 10 * (level - 3),
        30,
        stats,
        [bolt],
        "Medium",
        {},
        0,
        {bolt.name: level // 2},
    )
    combat.reset_actor(spirit)
    spirit.owner = actor
    spirit.creature_type = "Undead"
    spirit.is_undead_spirit = True
    spirit.sheet_traits = {"immunities": ["Necrotic", "Poison", "Poisoned", "Exhaustion"]}
    spirit.rounds_left = 10 if improved else 600
    spirit.mastery_bonus = 0
    if improved:
        dk = f.level(actor, "death_knight")
        f.temporary(spirit, dk + cha, MASTERY)
        spirit.mastery_bonus = (dk + 1) // 2
    highest = max((getattr(u, "actor_id", 0) for u in f.units(grid)), default=0)
    grid.last_summon_id = max(highest, getattr(grid, "last_summon_id", 0)) + 1
    spirit.actor_id = grid.last_summon_id
    actor.undead_spirit = spirit
    f.allies(actor, grid).append(spirit)
    grid.repositionActor(spirit, coord)
    f.on_cast(actor, grid, SUMMON, level, [])
    return True


def execute(actor, grid, choice):
    from dataclasses import replace
    from engine import combat

    target = grid.arrayCenters[choice.targets[0]]
    if choice.name in (SUMMON, UNHOLY):
        return _summon(actor, grid, choice.targets[0], choice.name == UNHOLY)
    if choice.name == FLIGHT and f.spend(actor, FLIGHT):
        f.apply(actor, FLIGHT, actor, 100, value=30)
        actor.fly_speed = 30
        return True
    if choice.name == SHOVE:
        if get_size_cat(target) in ("Huge", "Gargantuan"):
            return False
        ability = max(("Strength", "Dexterity"), key=lambda key: f.stat(target, key))
        if f.rollSave(target, ability, 8 + actor.proficiency + f.stat(actor, "Strength"), grid):
            f.apply(target, "Prone", target, 1)
        return True
    if choice.name == LIGHT:
        weapon = _offhand(actor)
        if not weapon:
            return False
        if not f.trained(actor, "Two-Weapon Fighting"):
            weapon = replace(weapon, dmgMod=min(0, weapon.dmgMod))
        actor.light_attack = True
        try:
            combat.resolve_strike(actor, target, weapon, grid)
        finally:
            actor.light_attack = False
        return True
    return False
