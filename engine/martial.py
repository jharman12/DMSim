"""Weapon interactions for campaign combatants."""

from engine.features import allies, effect, level, nearby, stat, units
from engine.dice import rollDice


def initiative(actor):
    if level(actor, "rogue.outlaw") >= 3:
        return actor.initMod + max(0, stat(actor, "Charisma"))
    return actor.initMod


def weapon_damage(actor, weapon, count, sides, grid):
    rolls = rollDice(count, sides, grid) if count and sides else []
    if (
        "Great Weapon Fighting" in getattr(actor, "sheet_traits", {}).get("feats", ())
        and weapon.attackType == "Melee"
        and any(
            name in weapon.name.lower()
            for name in ("greatsword", "greataxe", "lance", "halber", "maul", "glaive", "pike")
        )
    ):
        rolls = [max(3, value) for value in rolls]
    return sum(rolls) + int(weapon.dmgMod)


def attempted(actor, target, weapon, reaction):
    if not reaction and level(actor, "rogue.outlaw") >= 3 and weapon.attackType == "Melee":
        actor.fancy_footwork = getattr(actor, "fancy_footwork", set())
        actor.fancy_footwork.add(target)


def _sneak_attack(actor, target, weapon, grid):
    if effect(actor, "Poisoned") or getattr(actor, "disadvantage", False):
        return False
    if weapon.attackType != "Ranged" and not any(
        w in weapon.name.lower()
        for w in ("dagger", "rapier", "shortsword", "short sword", "scimitar", "whip", "dart")
    ):
        return False
    if getattr(actor, "advantage", False):
        return True
    if any(
        a is not actor and a.health > 0 and not a.cc and nearby(a, target, grid, 5)
        for a in allies(actor, grid)
    ):
        return True
    # Rakish Audacity grants another way to qualify for Sneak Attack.
    return (
        level(actor, "rogue.outlaw") >= 3
        and nearby(actor, target, grid, 5)
        and not any(
            u is not actor and u is not target and u.alive and nearby(actor, u, grid, 5)
            for u in units(grid)
        )
    )


def bonus_damage(actor, target, weapon, grid, critical):
    if not getattr(actor, "builds", None):
        return 0
    # A reaction on another creature's turn gets its own once-per-turn checks.
    turn = getattr(grid, "turn_serial", 0)
    count = 2 if critical else 1
    bonus = 0
    if (
        level(actor, "hunter.marksmanship") >= 3
        and target.health < target.maxHealth
        and getattr(actor, "colossus_turn", None) != turn
    ):
        actor.colossus_turn = turn
        bonus += sum(rollDice(count, 8, grid))
    rogue = level(actor, "rogue.outlaw")
    if rogue and getattr(actor, "sneak_turn", None) != turn and _sneak_attack(actor, target, weapon, grid):
        actor.sneak_turn = turn
        bonus += sum(rollDice(count * ((rogue + 1) // 2), 6, grid))
    return bonus
