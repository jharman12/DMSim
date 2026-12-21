"""Targetable companions. Approximate movement with ordinary walkable hexes.

A companion shares the owner's attack decisions but has its own hit points,
conditions and board footprint. It never takes a second autonomous Attack.
"""

from engine import features
from engine.size_utils import get_actor_anchor, get_actor_anchor_index, actor_min_distance
from engine.targeting import calcMoveHexes
from engine.utils import safe_log


COMMANDS = {"Command Beast", "Attack with Beast", "Command Familiar"}


def create(owner):
    from model.monster import Monster
    from model.weapon import WeaponNew

    traits = getattr(owner, "sheet_traits", {})
    kind = str(traits.get("companion", "")).strip().title()
    if kind == "None":
        return
    hunter = max(features.level(owner, "hunter.beast_mastery"), features.level(owner, "hunter.survival"))
    demon = features.level(owner, "warlock.demonology")
    if hunter < 3 and not demon:
        return
    pb = owner.proficiency
    if hunter >= 3:
        kind = kind if kind in ("Land", "Sea", "Sky") else "Land"
        mod = features.stat(owner, "Wisdom")
        hp = (4 if kind == "Sky" else 5) * (hunter + 1)
        ac, speed = 13 + mod, {"Land": 40, "Sea": 10, "Sky": 60}[kind]
        size = "Small" if kind == "Sky" else "Medium"
        weapon = WeaponNew(
            "Beast's Strike", "Melee", 5, pb + mod, [4 if kind == "Sky" else 8], [1], 2 + mod
        )
        weapon.damage_type = "Slashing"
        label = f"Beast of the {kind}"
    else:
        label, kind = "Fel Imp (approx.)", "Imp"
        hp, ac, speed, size = 10, 13, 40, "Tiny"
        weapon = WeaponNew("Firebolt", "Ranged", 60, pb + features.stat(owner, "Charisma"), [6], [1], 2)
        weapon.damage_type = "Fire"
    stats = dict(Strength=14, Dexterity=14, Constitution=14, Intelligence=8, Wisdom=14, Charisma=11)
    pet = Monster(f"{owner.name} - {label}", ac, hp, speed, stats, [weapon], size, {}, 0, {})
    pet.companion_kind = kind
    pet.owner = owner
    pet.reaction_mode = getattr(owner, "reaction_mode", "Automatic")
    pet.companion_note = "Approximate companion stats and movement. Command on owner's turn."
    return pet


def attach(team):
    """Called only on fresh rosters. Deepcopy and pickle preserve both links."""
    for owner in list(team):
        if getattr(owner, "companion", None) in team:
            continue
        pet = create(owner)
        if pet:
            owner.companion = pet
            team.append(pet)
    from engine.steeds import attach as attach_steeds
    attach_steeds(team)


def target_rule(name):
    return (120, "enemy") if name in COMMANDS else None


def _destination(pet, target, grid):
    origin = get_actor_anchor_index(pet, grid)
    if origin is None:
        return None
    reach = pet.weaponList[0].range / 5
    if actor_min_distance(origin, target, grid) <= reach:
        return grid._coord_list[origin]
    if getattr(pet, "restrained", None):
        return None
    for i in calcMoveHexes(pet, grid):
        if actor_min_distance(i, target, grid) <= reach:
            return grid._coord_list[i]


def legal_target(actor, grid, name, coord):
    pet = getattr(actor, "companion", None)
    target = grid.arrayCenters.get(coord)
    if (
        not pet
        or not pet.alive
        or pet.cc
        or not target
        or not target.alive
        or pet not in features.allies(actor, grid)
        or target in features.allies(actor, grid)
        or getattr(actor, "_commanded", False)
        or not features.nearby(actor, target, grid, 120)
    ):
        return False
    if pet.companion_kind == "Imp":
        if name != "Command Familiar" or not pet.reaction or pet.reaction_mode == "Never":
            return False
    elif name not in ("Command Beast", "Attack with Beast"):
        return False
    return _destination(pet, target, grid) is not None


def choices(actor, grid):
    from engine.combat import myAction, monster_weapon_average

    pet = getattr(actor, "companion", None)
    if not pet or not pet.alive or getattr(actor, "_commanded", False):
        return []
    origin = get_actor_anchor(actor, grid)
    imp = pet.companion_kind == "Imp"
    name = "Command Familiar" if imp else "Command Beast"
    targets = [
        get_actor_anchor(t, grid) for t in features.units(grid) if t not in features.allies(actor, grid)
    ]
    target = next((c for c in targets if legal_target(actor, grid, name, c)), None)
    if target is None:
        return []
    value = monster_weapon_average(pet.weaponList[0])
    if imp:
        return [myAction(name, "feature", value, 1, origin, origin, [target])]
    return [
        myAction(name, "feature", value, 1, origin, origin, [target], action_type="bonus_action"),
        myAction("Attack with Beast", "feature", value + 5 * actor.twoAttacks, 1, origin, origin, [target]),
    ]


def execute(actor, grid, choice):
    from engine.combat import resolve_strike

    if (
        len(choice.targets) != 1
        or (choice.action_type == "bonus_action") != (choice.name == "Command Beast")
        or not legal_target(actor, grid, choice.name, choice.targets[0])
    ):
        return False
    pet = actor.companion
    target = grid.arrayCenters[choice.targets[0]]
    if pet.companion_kind == "Imp" and not features.reaction_allowed(pet, grid, choice.name):
        return False
    dest = _destination(pet, target, grid)
    if dest != get_actor_anchor(pet, grid) and not grid.moveActor(pet, dest):
        return False
    actor._commanded = True
    familiar = pet.companion_kind == "Imp"
    if familiar:
        pet.reaction = 0
    safe_log(f"{actor.name} commands {pet.name}. {pet.companion_note}", grid)
    resolve_strike(pet, target, pet.weaponList[0], grid, reaction=familiar)
    if choice.name != "Command Beast":
        # Sacrifice exactly one attack, retaining any Extra Attack against the same foe.
        for _ in range(actor.twoAttacks):
            weapon = next(
                (
                    w
                    for w in actor.weaponList
                    if target.alive and features.nearby(actor, target, grid, w.range)
                ),
                None,
            )
            if weapon:
                resolve_strike(actor, target, weapon, grid)
    return True


def dismiss_orphans(team):
    for pet in team:
        if getattr(pet, "owner", None) and not pet.owner.alive:
            pet.alive = 0
            pet.health = 0
