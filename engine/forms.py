"""Actor-owned transformations, brews, elemental rage and placed totems."""

from dataclasses import dataclass

from engine import features as f
from engine.dice import rollDice, rollSave
from engine.size_utils import (
    actor_min_distance,
    can_place_footprint,
    compute_footprint,
    get_actor_anchor,
    get_size_cat,
)
from model.weapon import WeaponNew


@dataclass
class Totem:
    name: str
    coord: tuple
    remaining: int = 10
    health: int = 1
    ac: int = 10


def restore_sheet(a):
    _end_tree(a)
    a.totem = None
    a.brew_dice = None
    a.primal_used = False
    if getattr(a, "active_form", None):
        (a.ac, a.maxSpeed, a.size, a.modDict, a.weaponList, a.twoAttacks) = a.original_form
        a.active_form = a.original_form = None


def revert(a, grid):
    _end_tree(a, grid)
    _reveal(a)
    if not getattr(a, "active_form", None):
        return
    anchor = get_actor_anchor(a, grid)
    used = a.maxSpeed - a.speed
    if a.temp_source == a.active_form:
        a.temp_hp, a.temp_source = 0, ""
    (a.ac, a.maxSpeed, a.size, a.modDict, a.weaponList, a.twoAttacks) = a.original_form
    a.speed = max(0, a.maxSpeed - used)
    a.active_form = a.original_form = None
    if anchor is not None:
        grid.repositionActor(a, anchor)


def disengaged(mover):
    return invisible(mover) or any(
        f.effect(mover, name)
        for name in ("Prowl", "Patient Defense", "Disengage", "Fel Rush", "Breath of Eons", "Dream Flight")
    )


def disadvantage(attacker, target, grid):
    if invisible(target) or any(
        e.name == "Roared" and e.source is not target for e in getattr(attacker, "effects", ())
    ):
        return True
    distracted = f.effect(attacker, "Distract")
    if distracted and distracted.source is not target and f.level(target, "shaman.enhancement") < 3:
        return True
    if f.effect(target, "Patient Defense"):
        return True
    if not hasattr(grid, "party"):
        return False
    for guard in f.allies(target, grid):
        if (
            guard is target
            or getattr(guard, "active_form", "") != "Bear Form"
            or not f.nearby(guard, target, grid, 5)
        ):
            continue
        if f.effect(target, "Growl", guard):
            return True
        if f.reaction_allowed(guard, grid, "Growl"):
            guard.reaction = 0
            f.apply(target, "Growl", guard, 1, expiry="start")
            return True
    return False


def after_attack(actor, target, weapon, grid, natural, reaction):
    from engine.combat import resolve_strike

    _reveal(actor)
    if reaction:
        return
    if f.effect(actor, "Rage") and target not in f.allies(actor, grid):
        actor.used_features.add("Rage maintained")
    if weapon.name == "Pounce" and getattr(actor, "active_form", None) == "Cat Form":
        actor.speed += 20
        f.apply(actor, "Prowl", actor, 1)
    if (
        natural >= 18
        and weapon.attackType == "Melee"
        and target.health > 0
        and f.level(actor, "shaman.enhancement") >= 14
        and "Fury" not in actor.used_features
    ):
        actor.used_features.add("Fury")
        resolve_strike(actor, target, weapon, grid)


def redirect(actor, target, weapon, grid):
    if (
        weapon.attackType != "Melee"
        or not getattr(target, "reaction", 0)
        or f.level(target, "monk.brewmaster") < 6
        or actor in f.allies(target, grid)
    ):
        return None
    victim = next(
        (
            t
            for t in f.units(grid)
            if t is not actor
            and t.health > 0
            and t not in f.allies(target, grid)
            and f.nearby(t, target, grid, 5)
        ),
        None,
    )
    if (
        victim
        and target.resources.get("Focus")
        and f.reaction_allowed(target, grid, "Redirect Attack")
        and f.spend(target, "Focus")
    ):
        target.reaction = 0
        if "Blue Lightning" in _brews(target) and f.nearby(target, actor, grid, 5):
            _punch(target, actor, grid, reaction=True)
        return victim
    return None


FORMS = {"Cat Form": "druid.feral", "Bear Form": "druid.guardian"}
TOTEMS = ("Earthbind Totem", "Wind Rush Totem", "Tremor Totem", "Primal Knowledge Totem")
ELEMENTS = {
    "Icefury": ("Cold", 8, "Fire", 10),
    "Lava Burst": ("Fire", 4, "Lightning", 8),
    "Lightning Bolt": ("Lightning", 6, "Cold", 6),
}


def _rage(a):
    level = f.level(a, "shaman")
    return 2 + int(level >= 9) + int(level >= 16)


def _martial(a):
    return 6 + 2 * sum(f.level(a, "monk") >= n for n in (5, 11, 17))


def _brews(a):
    if f.level(a, "monk.brewmaster") < 6:
        return []
    choices = ["Cinnamon Dragon", "Heavenly Spirit", "Refreshing Dip"]
    if f.level(a, "monk.brewmaster") >= 11:
        choices.extend(["Blue Lightning", "Drunkard's Luck", "Stumbling Monk"])
    selected = [name.replace("’", "'") for name in a.sheet_traits.get("brews", [])]
    return [n for n in dict.fromkeys(selected) if n in choices][: 2 if f.level(a, "monk") >= 17 else 1]


def lucky(a):
    return "Drunkard's Luck" in _brews(a)


def _punch(a, t, grid, *, reaction=False):
    from engine.combat import resolve_strike

    dex = f.stat(a, "Dexterity")
    fist = WeaponNew("Unarmed Strike", "Melee", 5, dex, f"d{_martial(a)}", 1, dex)
    fist.damage_type = "Bludgeoning"
    return resolve_strike(a, t, fist, grid, reaction=reaction)


def _patient_defense(a, target, grid):
    if not f.spend(a, "Focus"):
        f.apply(a, "Disengage", a, 1)
        return
    f.apply(a, "Patient Defense", a, 1, expiry="start")
    a.speed += 10
    if f.level(a, "monk") >= 10:
        f.temporary(a, sum(rollDice(2, _martial(a), grid)), "Patient Defense")
    if f.level(a, "monk.brewmaster") >= 17:
        a.speed += a.maxSpeed + 10
    if target is not a and target.health > 0:
        _punch(a, target, grid)


def _fits(a, grid, size):
    anchor = get_actor_anchor(a, grid)
    return (
        anchor is not None
        and can_place_footprint(anchor, size, grid, a)
        and not any(c in getattr(grid, "walls", ()) for c in compute_footprint(anchor, size, grid))
    )


def _shift(a, grid, name, *, free=False):
    bear = name == "Bear Form"
    size = "Large" if bear else "Medium"
    if not _fits(a, grid, size) or (not free and not f.spend(a, "Wild Shape")):
        return False
    level = f.level(a, "druid")
    a.original_form = (a.ac, a.maxSpeed, a.size, a.modDict, a.weaponList, a.twoAttacks)
    a.active_form = name
    wisdom = f.stat(a, "Wisdom")
    a.ac = (15 if bear else 13) + wisdom
    f.temporary(a, 3 * level, name)
    a.size = size
    a.modDict = dict(a.modDict, Strength=a.modDict["Wisdom"], Dexterity=a.modDict["Wisdom"])
    new_speed = 30 if bear else 40
    a.speed = max(0, a.speed + new_speed - a.maxSpeed)
    a.maxSpeed = new_speed
    a.twoAttacks = int(bear)
    weapon = WeaponNew(
        "Mangle" if bear else "Pounce",
        "Melee",
        5,
        wisdom,
        "d8" if bear else "d10",
        1 + sum(level >= n for n in (5, 11, 17)),
        wisdom,
    )
    weapon.damage_type = "Slashing"
    a.weaponList = [weapon]
    grid.repositionActor(a, get_actor_anchor(a, grid))
    return True


DRUID_SPELLS = {"Feral Prowl": 2, "Roar of Ursoc": 2, "Innervate": 5, "Tranquility": 6, "Tree of Life": 8}
PULSE = "Tranquility Heal"


def invisible(a):
    return bool(f.effect(a, "Feral Prowl") and not f.effect(a, "Moonfire"))


def _reveal(a):
    prowl = f.effect(a, "Feral Prowl")
    if prowl:
        a.effects.remove(prowl)


def tree_spell(actor, spell):
    return bool(spell.get("source") == "Druid" and f.effect(actor, "Tree of Life"))


def _end_tree(a, grid=None):
    if not getattr(a, "tree_stats", None):
        return
    used = max(0, a.maxSpeed - a.speed)
    a.size, a.maxSpeed = a.tree_stats
    a.tree_stats = None
    a.ac -= 2
    a.speed = max(0, a.maxSpeed - used)
    tree = f.effect(a, "Tree of Life")
    if tree:
        a.effects.remove(tree)
    if grid is not None and (anchor := get_actor_anchor(a, grid)) is not None:
        grid.repositionActor(a, anchor)


def _druid_slot(a, name):
    return next((str(n) for n in range(DRUID_SPELLS[name], 10) if a.spellSlots.get(str(n))), None)


def _druid_options(a, grid):
    if not f.level(a, "druid") or f.effect(a, "Rage"):
        return
    focus = getattr(a, "concentration_spell", None)
    if getattr(focus, "spell_name", "") == "Tranquility":
        value = sum(
            min(12, t.maxHealth - t.health)
            for t in f.allies(a, grid)
            if t.alive and f.nearby(a, t, grid, 60)
        )
        yield PULSE, "bonus_action", value
    if getattr(a, "_slot_spent", False) or getattr(a, "active_form", None):
        return
    for name in DRUID_SPELLS:
        if name not in a.spells or not _druid_slot(a, name):
            continue
        if name == "Innervate":
            yield name, "action", 4 if a.resources.get("Wild Shape", 0) == 0 else 0
        elif name == "Tranquility":
            yield name, "action", 0 if focus else 20
        elif not getattr(a, "tree_stats", None):
            if name == "Tree of Life":
                if _fits(a, grid, "Large"):
                    yield name, "bonus_action", 25
            elif f.level(a, "druid.feral") >= 3 or f.level(a, "druid.guardian") >= 3:
                if _fits(a, grid, "Large" if f.level(a, "druid.guardian") else "Medium"):
                    yield name, "bonus_action", 55


def _cast_druid(a, grid, name, target):
    from engine.combat import takeHealing
    from model.warcraft_spells import _concentrate

    if name == PULSE:
        slot = a.concentration_spell.tier
        amount = sum(rollDice(slot - 4, 8, grid)) + f.stat(a, "Wisdom")
        for t in f.allies(a, grid):
            if t.alive and f.nearby(a, t, grid, 60):
                takeHealing(a, t, amount, grid, spell=True)
        return True
    slot = _druid_slot(a, name)
    if name == "Innervate":
        if not hasattr(target, "spellSlots"):
            return False
        target.spellSlots["4"] = target.spellSlots.get("4", 0) + 1
        if "Wild Shape" in a.resources:
            a.resources["Wild Shape"] = min(a.resource_max["Wild Shape"], a.resources["Wild Shape"] + 1)
    elif name == "Tranquility":
        _concentrate(a, grid, name, 10)
        a.concentration_spell.tier = int(slot)
    elif name == "Tree of Life":
        used = max(0, a.maxSpeed - a.speed)
        a.tree_stats = (a.size, a.maxSpeed)
        a.ac += 2
        a.size, a.maxSpeed, a.speed = "Large", 10, max(0, 10 - used)
        a.restrained = []
        if getattr(a, "cc_condition", "") in ("Paralyzed", "Restrained"):
            a.cc = []
        grid.repositionActor(a, get_actor_anchor(a, grid))
        f.temporary(a, 10, name)
        f.apply(a, name, a, 10, expiry="start")
    else:
        form = "Bear Form" if f.level(a, "druid.guardian") else "Cat Form"
        if not _shift(a, grid, form, free=True):
            return False
        f.apply(a, name, a, 10 if name == "Feral Prowl" else 1, expiry="start")
    a.spellSlots[slot] -= 1
    a._slot_spent = True
    return True


def options(a, grid):
    if not getattr(a, "builds", None):
        return
    yield from _druid_options(a, grid)
    if getattr(a, "tree_stats", None):
        return
    active = getattr(a, "active_form", None)
    if active:
        yield "Revert Form", "bonus_action", 0
        if getattr(a, "_slot_spent", False):
            return
        for key, left in a.spellSlots.items():
            n = int(key)
            if n and left > 0:
                if active == "Cat Form":
                    count = sum(
                        t.health > 0 and t not in f.allies(a, grid) and f.nearby(a, t, grid, 5)
                        for t in f.units(grid)
                    )
                    yield f"Primal Wrath {n}", "action", count * (7 * n + f.stat(a, "Wisdom")) * 0.65
                else:
                    yield f"Frenzied Regeneration {n}", "bonus_action", max(0, 5 * n - a.temp_hp)
        return
    for name, key in FORMS.items():
        if (
            f.level(a, key) >= 3
            and a.resources.get("Wild Shape")
            and _fits(a, grid, "Large" if name == "Bear Form" else "Medium")
        ):
            yield name, "bonus_action", 50
    if f.level(a, "monk.brewmaster") >= 3:
        yield "Martial Arts Strike", "bonus_action", 6
        if a.resources.get("Focus"):
            yield "Patient Defense", "bonus_action", 4
            yield "Patient Defense + Strike", "bonus_action", 13
            yield "Flurry of Blows", "bonus_action", 14 if a.health > a.maxHealth / 2 else 10
        if "Cinnamon Dragon" in _brews(a):
            yield "Cinnamon Dragon", "action", 1.6 * (_martial(a) + 1)
    if f.level(a, "shaman"):
        raging = f.effect(a, "Rage")
        if not raging and a.resources.get("Rage"):
            yield "Rage", "bonus_action", 9
        elif raging and f.level(a, "shaman") < 15:
            yield "Maintain Rage", "bonus_action", 0 if "Rage maintained" in a.used_features else 1
        if f.level(a, "shaman.elemental") >= 3 and (raging or a.resources.get("Rage")):
            for name, (damage, die, _, _) in ELEMENTS.items():
                trigger = any(f.effect(t, damage + " vulnerability") for t in f.units(grid))
                yield name, "bonus_action", _rage(a) * (die + 1) / 2 + 4 + 6 * trigger
        if f.level(a, "shaman") >= 3:
            for name in TOTEMS:
                if (
                    name == "Primal Knowledge Totem"
                    and getattr(a, "primal_used", False)
                    and not a.resources.get("Rage")
                ):
                    continue
                yield name, "bonus_action", 0 if getattr(a, "totem", None) else int(name == TOTEMS[0]) * 3


def target_rule(name):
    if name == "Innervate":
        return 30, "ally"
    if name in DRUID_SPELLS or name == PULSE:
        return 0, "self"
    if name == "Attack Totem":
        return 600, "point"
    if name in TOTEMS:
        return 10, "point"
    if name in ELEMENTS or name == "Cinnamon Dragon":
        return 30, "enemy"
    if name in ("Patient Defense + Strike", "Martial Arts Strike", "Flurry of Blows"):
        return 5, "enemy"
    if (
        name in FORMS
        or name in ("Revert Form", "Patient Defense", "Rage", "Maintain Rage")
        or name.startswith(("Primal Wrath ", "Frenzied Regeneration "))
    ):
        return 0, "self"
    return None


def _totem_target(a, grid, coord):
    from engine.targeting import drawLine

    if coord not in grid._coord_idx:
        return None
    owner = next(
        (
            u
            for u in f.units(grid)
            if getattr(u, "totem", None)
            and u.totem.coord == coord
            and u.totem.health > 0
            and u not in f.allies(a, grid)
        ),
        None,
    )
    if not owner:
        return None
    distance = actor_min_distance(grid._coord_idx[coord], a, grid) * 5
    weapons = [w for w in a.weaponList if w.range >= distance]
    if not weapons or (
        distance and any(c in grid.walls for c in drawLine(get_actor_anchor(a, grid), coord, grid))
    ):
        return None
    return owner, max(weapons, key=lambda w: w.attackMod)


def legal_totem(actor, grid, coord):
    return bool(_totem_target(actor, grid, coord))


def totem_attacks(actor, grid):
    from engine.combat import myAction

    for owner in f.units(grid):
        totem = getattr(owner, "totem", None)
        if totem and legal_totem(actor, grid, totem.coord):
            origin = get_actor_anchor(actor, grid)
            return [myAction("Attack Totem", "feature", 2, 1, origin, origin, [totem.coord])]
    return []


def _attack_totem(a, grid, coord):
    from engine.combat import attack_roll, monster_weapon_damage
    from engine.martial import weapon_damage
    from engine.utils import safe_log

    pair = _totem_target(a, grid, coord)
    if not pair:
        return False
    owner, weapon = pair
    natural = attack_roll(a, grid)
    bonus = weapon.attackMod + (a.proficiency if a.is_player else 0)
    if natural == 20 or natural != 1 and natural + bonus >= owner.totem.ac:
        amount = (
            weapon_damage(a, weapon, weapon.diceCount, int(weapon.diceType[1:]), grid)
            if a.is_player
            else monster_weapon_damage(weapon, grid)
        )
        if amount > 0:
            safe_log(f"{a.name} destroys {owner.name}’s {owner.totem.name}", grid)
            owner.totem.health = 0
            owner.totem = None
            return True
    safe_log(f"{a.name} fails to damage {owner.totem.name}", grid)
    return True


def execute(a, grid, choice):
    from engine.combat import takeDmg

    name = choice.name
    if name == "Attack Totem":
        return (
            choice.action_type == "action"
            and len(choice.targets) == 1
            and _attack_totem(a, grid, choice.targets[0])
        )
    if (
        len(choice.targets) != 1
        or not f.legal_target(a, grid, name, choice.targets[0])
        or not any(n == name and kind == choice.action_type for n, kind, _ in options(a, grid))
    ):
        return False
    coord = choice.targets[0]
    target = grid.arrayCenters[coord]
    if name in DRUID_SPELLS or name == PULSE:
        return _cast_druid(a, grid, name, target)
    if name in FORMS:
        return _shift(a, grid, name)
    if name == "Revert Form":
        revert(a, grid)
    elif name.startswith(("Primal Wrath ", "Frenzied Regeneration ")):
        key = name.split()[-1]
        a.spellSlots[key] -= 1
        a._slot_spent = True
        if name.startswith("Frenzied"):
            f.temporary(a, int(key) * 5, "Frenzied Regeneration")
        else:
            wisdom = f.stat(a, "Wisdom")
            _reveal(a)
            amount = sum(rollDice(2 * int(key), 6, grid)) + wisdom
            for t in f.units(grid):
                if (
                    t not in f.allies(a, grid)
                    and t.health > 0
                    and f.nearby(a, t, grid, 5)
                    and rollSave(t, "Dexterity", 8 + wisdom + a.proficiency, grid)
                ):
                    takeDmg(a, t, amount, grid, "Slashing")
    elif name.startswith("Patient Defense"):
        _patient_defense(a, target, grid)
    elif name in ("Martial Arts Strike", "Flurry of Blows"):
        count = 1
        if name == "Flurry of Blows":
            if not f.spend(a, "Focus"):
                return False
            count = 3 if f.level(a, "monk") >= 10 else 2
        for _ in range(count):
            if target.health > 0:
                _punch(a, target, grid)
        if "Stumbling Monk" in _brews(a):
            _patient_defense(a, target, grid)
    elif name == "Cinnamon Dragon":
        _cone(a, grid, coord)
    elif name in TOTEMS:
        if name == "Primal Knowledge Totem":
            if getattr(a, "primal_used", False) and not f.spend(a, "Rage"):
                return False
            a.primal_used = True
        a.totem = Totem(name, coord)
    elif name in ("Rage", "Maintain Rage") or name in ELEMENTS:
        if not f.effect(a, "Rage"):
            if not f.spend(a, "Rage"):
                return False
            from engine.persistent import end_concentration

            end_concentration(a, grid)
            f.apply(a, "Rage", a, 100)
        a.used_features.add("Rage maintained")
        if name in ELEMENTS:
            _element(a, target, grid, name)
    else:
        return False
    return True


def _element(a, target, grid, name):
    from engine.combat import attack_roll, _attack_hits, takeDmg

    kind, die, trigger, extra = ELEMENTS[name]
    amount = sum(rollDice(_rage(a), die, grid))
    mod = a.proficiency + f.stat(a, "Constitution")
    if name == "Icefury":
        hit = _attack_hits(target, attack_roll(a, grid), mod, grid)
    else:
        hit = rollSave(target, "Dexterity", 8 + mod, grid)
    if hit or name != "Icefury":
        takeDmg(a, target, amount if hit else amount // 2, grid, kind)
    if hit:
        f.apply(target, trigger + " vulnerability", a, 2, value=extra)
    if f.level(a, "shaman.elemental") < 14:
        return
    if name == "Icefury":
        f.apply(target, "Icefury", a, 1, expiry="start", value=amount // 2)
        return
    if name == "Lava Burst":
        f.apply(target, "Burning", a, 100, expiry="manual", value=1)
    for t in f.units(grid):
        if t is target or t.health <= 0 or t in f.allies(a, grid):
            continue
        if name == "Lava Burst" and f.nearby(target, t, grid, 10):
            f.apply(t, "Burning", a, 100, expiry="manual", value=1)
        if name == "Lightning Bolt" and f.nearby(target, t, grid, 30):
            failed = rollSave(t, "Dexterity", 8 + mod, grid)
            takeDmg(a, t, amount if failed else amount // 2, grid, kind)
            break


def _cone(a, grid, aim):
    from engine.combat import takeDmg
    from engine.targeting import drawLine

    origin = get_actor_anchor(a, grid)
    # In doubled-height coordinates a one-column displacement spans sqrt(3)
    # times the vertical unit. The cone's full width equals distance from origin.
    dx, dy = aim[0] - origin[0], aim[1] - origin[1]
    amount = sum(rollDice(4, _martial(a), grid))
    for t in f.units(grid):
        if a is t or t.health <= 0 or not f.nearby(a, t, grid, 30):
            continue
        dest = get_actor_anchor(t, grid)
        x, y = dest[0] - origin[0], dest[1] - origin[1]
        if 2 * (3**0.5) * abs(dx * y - dy * x) > 3 * dx * x + dy * y:
            continue
        if any(c in grid.walls for c in drawLine(origin, dest, grid)):
            continue
        failed = rollSave(t, "Dexterity", 8 + a.proficiency + f.stat(a, "Wisdom"), grid)
        if failed:
            f.apply(t, "Poisoned", t, 1)
        takeDmg(a, t, amount if failed else amount // 2, grid, "Fire")


def movement(a, grid):
    from engine import traps

    traps.movement(a, grid)
    if not getattr(a, "alive", True) or getattr(a, "health", 1) <= 0:
        return
    from model.warcraft_spells import movement

    movement(a, grid)
    if f.level(a, "monk.brewmaster") < 17 or not f.effect(a, "Patient Defense"):
        return
    for t in f.units(grid):
        if (
            t in f.allies(a, grid)
            or t.health <= 0
            or not f.nearby(a, t, grid, 5)
            or f.effect(t, "Frenzy", a)
        ):
            continue
        f.apply(t, "Frenzy", a, 1)
        if (
            _punch(a, t, grid)
            and t.health > 0
            and rollSave(t, "Dexterity", 8 + a.proficiency + f.stat(a, "Wisdom"), grid)
        ):
            f.apply(t, "Prone", t, 1)


def begin(a, grid):
    if getattr(a, "tree_stats", None):
        if not f.effect(a, "Tree of Life"):
            _end_tree(a, grid)
            a.speed = a.maxSpeed
        else:
            a.speed = 10
            a.restrained = []
            return
    if hasattr(grid, "party"):
        for source in f.units(grid):
            if source is not a and f.effect(source, "Roar of Ursoc") and f.nearby(source, a, grid, 5):
                f.apply(a, "Roared", source, 1, expiry="start")
    if f.effect(a, "Hinder"):
        a.speed = max(0, a.speed - 10)
    if f.effect(a, "Earthbind Totem"):
        a.speed = max(0, a.speed - 10)
    if f.effect(a, "Wind Rush Totem"):
        a.speed += 10
    if f.effect(a, "Tremor Totem") and getattr(a, "cc", None):
        if any(condition in ("Charmed", "Frightened") for condition in a.cc):
            a.cc = []


def end(a, grid):
    rage = f.effect(a, "Rage")
    if rage and (a.health <= 0 or (f.level(a, "shaman") < 15 and "Rage maintained" not in a.used_features)):
        a.effects.remove(rage)
    totem = getattr(a, "totem", None)
    if not totem:
        return
    if totem.health <= 0 or totem.coord not in grid._coord_idx:
        a.totem = None
        return
    idx = grid._coord_idx[totem.coord]
    for t in f.units(grid):
        ally = t in f.allies(a, grid)
        if ally != (totem.name == "Earthbind Totem") and actor_min_distance(idx, t, grid) <= 6:
            f.apply(t, totem.name, a, 1)
    totem.remaining -= 1
    if not totem.remaining:
        a.totem = None


def on_strike(a, t, weapon, grid, critical, reaction):
    bonus = []
    multiplier = 2 if critical else 1
    if f.effect(a, "Rage"):
        if weapon.attackType == "Melee":
            bonus.append((_rage(a), getattr(weapon, "damage_type", "")))
        if f.level(a, "shaman.enhancement") >= 3:
            mode = a.sheet_traits.get("protector", "Lightning")
            if mode in ("Distract", "Hinder"):
                f.apply(t, mode, a, 1, expiry="start")
            else:
                damage = mode if mode in ("Cold", "Fire", "Lightning") else "Lightning"
                bonus.append((sum(rollDice(multiplier, 4, grid)), damage))
    if (
        weapon.name == "Pounce"
        and getattr(a, "active_form", None) == "Cat Form"
        and (getattr(a, "advantage", False) or f.effect(a, "Prowl") or invisible(a))
        and not getattr(a, "disadvantage", False)
        and not f.effect(a, "Poisoned")
    ):
        count = 1 + sum(f.level(a, "druid") >= n for n in (6, 9, 12, 15, 18))
        bonus.append((sum(rollDice(count * multiplier, 6, grid)), "Slashing"))
        if get_size_cat(t) not in ("Huge", "Gargantuan"):
            f.apply(t, "Prone", t, 1)
    return bonus


def resistant(t, damage_type, grid=None):
    if damage_type in ("", "Bludgeoning", "Piercing", "Slashing") and hasattr(grid, "party"):
        if any(
            getattr(getattr(u, "concentration_spell", None), "spell_name", "") == "Tranquility"
            and f.nearby(u, t, grid, 60)
            for u in f.allies(t, grid)
        ):
            return True
    if f.effect(t, "Rage"):
        if damage_type in ("", "Bludgeoning", "Slashing", "Piercing"):
            return True
        if f.level(t, "shaman.elemental") >= 10 and damage_type in ("Fire", "Cold", "Lightning"):
            return True
    return (
        "Heavenly Spirit" in _brews(t)
        and damage_type in t.sheet_traits.get("heavenly_types", ("Cold", "Necrotic"))[:2]
    )


def mitigate(a, t, grid, damage_type, amount):
    frozen = f.effect(a, "Icefury")
    if frozen:
        a.effects.remove(frozen)
        amount = max(0, amount - frozen.value)
    primed = f.effect(t, (damage_type or "") + " vulnerability")
    if primed:
        t.effects.remove(primed)
        amount += sum(rollDice(1, primed.value, grid))
    if not hasattr(grid, "party"):
        return amount
    for guard in f.allies(t, grid):
        if (
            guard is not t
            and f.level(guard, "shaman.enhancement") >= 6
            and guard.reaction
            and guard.health > 0
            and amount > 0
            and f.effect(guard, "Rage")
            and f.nearby(guard, t, grid, 30)
            and f.reaction_allowed(guard, grid, "Spirit Shield")
        ):
            guard.reaction = 0
            return max(0, amount - sum(rollDice(_rage(guard), 6, grid)))
    return amount


def on_heal(a, t, grid, actual, spell=False):
    if (
        actual
        and spell
        and getattr(a, "_slot_spent", False)
        and f.effect(a, "Tree of Life")
        and t.health < t.maxHealth
    ):
        t.health = min(t.maxHealth, t.health + sum(rollDice(1, 8, grid)))
    if actual and t.health < t.maxHealth and "Refreshing Dip" in _brews(t):
        if getattr(t, "brew_dice", None) is None:
            t.brew_dice = f.stat(t, "Wisdom") + f.level(t, "monk") // 2
        if t.brew_dice > 0:
            t.brew_dice -= 1
            t.health = min(t.maxHealth, t.health + sum(rollDice(1, _martial(t), grid)))
