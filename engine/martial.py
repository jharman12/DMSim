"""Weapon interactions for campaign combatants."""

from engine.features import allies, effect, level, nearby, stat, units
from engine.dice import rollDice


def initiative(actor):
    if level(actor, "rogue.outlaw") >= 3:
        return actor.initMod + max(0, stat(actor, "Charisma"))
    return actor.initMod


def weapon_damage(actor, weapon, count, sides, grid):
    feats = getattr(actor, "sheet_traits", {}).get("feats", ())
    heavy = (
        "Great Weapon Fighting" in feats
        and weapon.attackType == "Melee"
        and any(
            n in weapon.name.lower()
            for n in ("greatsword", "greataxe", "lance", "halber", "maul", "glaive", "pike")
        )
    )

    def roll():
        return sum(max(3, die) if heavy else die for die in rollDice(count, sides, grid))

    damage = roll() if count and sides else 0
    turn = getattr(grid, "turn_serial", 0)
    if count and sides and "Savage Attacker" in feats and getattr(actor, "savage_turn", None) != turn:
        actor.savage_turn = turn
        damage = max(damage, roll())
    return damage + int(weapon.dmgMod)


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
    if weapon.attackType == "Melee" and "Pack Fighting" in actor.sheet_traits.get("feats", ()):
        bonus += max(
            (
                1 + int("Pack Fighting" in getattr(ally, "sheet_traits", {}).get("feats", ()))
                for ally in allies(actor, grid)
                if ally is not actor and ally.health > 0 and not ally.cc and nearby(ally, target, grid, 5)
            ),
            default=0,
        )
    rogue = level(actor, "rogue.outlaw")
    if rogue and getattr(actor, "sneak_turn", None) != turn and _sneak_attack(actor, target, weapon, grid):
        actor.sneak_turn = turn
        bonus += sum(rollDice(count * ((rogue + 1) // 2), 6, grid))
    return bonus


def weapon_kind(weapon):
    name = weapon.name.lower().replace("halbert", "halberd")
    return next(
        (
            k
            for k in (
                "greatsword",
                "halberd",
                "lance",
                "shortsword",
                "longbow",
                "heavy crossbow",
                "javelin",
                "unarmed strike",
            )
            if k in name
        ),
        "",
    )


def damage_type(weapon):
    kind = weapon_kind(weapon)
    return getattr(weapon, "damage_type", "") or {
        "greatsword": "Slashing",
        "halberd": "Slashing",
        "lance": "Piercing",
        "shortsword": "Piercing",
        "longbow": "Piercing",
        "javelin": "Piercing",
        "heavy crossbow": "Piercing",
        "unarmed strike": "Bludgeoning",
    }.get(kind, "")


def mastery(actor, weapon):
    kind = weapon_kind(weapon)
    return (
        kind
        if kind and any(n.lower() == kind for n in getattr(actor, "sheet_traits", {}).get("masteries", ()))
        else ""
    )


def after_hit(actor, target, weapon, grid, dealt, reaction):
    from engine import combat, features
    from engine.dice import rollSave

    kind = mastery(actor, weapon)
    if not kind:
        return
    turn = getattr(grid, "turn_serial", 0)
    if kind == "halberd" and getattr(actor, "cleave_turn", None) != turn:
        candidates = [
            t
            for t in units(grid)
            if t is not target
            and t.health > 0
            and t not in allies(actor, grid)
            and nearby(t, target, grid, 5)
            and nearby(actor, t, grid, weapon.range)
        ]
        if candidates:
            actor.cleave_turn = turn
            combat.resolve_strike(
                actor, min(candidates, key=lambda t: t.health), weapon, grid, reaction=reaction, cleave=True
            )
    if target.health <= 0:
        return
    if kind == "lance" and not effect(target, "Prone"):
        if rollSave(target, "Constitution", 8 + actor.proficiency + stat(actor, "Strength"), grid):
            features.apply(target, "Prone", actor, 1, "stand")
    elif kind == "longbow" and dealt:
        if not effect(target, "Slow"):
            target.speed = max(0, target.speed - 10)
        features.apply(target, "Slow", actor, 1, "start")
    elif kind == "shortsword" and dealt:
        features.apply(target, "Vex", actor, 2 if getattr(actor, "_taking_turn", False) else 1)


def consume_vex(actor, target):
    entry = effect(target, "Vex", actor)
    if entry:
        target.effects.remove(entry)
    return bool(entry)
