"""Hunter spells, chapter 1 pp. 42-43. Traps live on their caster, not on terrain."""

from dataclasses import dataclass

from engine import features as f
from engine.dice import rollDice, rollSave
from engine.persistent import end_concentration
from engine.size_utils import (
    actor_min_distance,
    get_actor_anchor,
    get_size_cat,
    can_place_footprint,
    compute_footprint,
)
from engine.targeting import drawLine
from engine.utils import safe_log


FREEZE = "Freezing Trap"
EXPLODE = "Explosive Trap"
TRAPS = (FREEZE, EXPLODE)
STING = "Serpent Sting"


@dataclass
class Trap:
    spell_name: str
    coord: tuple
    dc: int
    inside: set
    rounds_remaining: int = 10
    effect: str = ""


def target_rule(name):
    if name in TRAPS:
        return 60, "point"
    if name == STING:
        return 600, "enemy"


def recommend(actor, grid, name):
    """Intercept an approaching creature outside the party's current footprint."""
    origin = get_actor_anchor(actor, grid)
    allies = f.allies(actor, grid)
    foes = [u for u in f.units(grid) if u not in allies and u.alive]
    foes.sort(key=lambda u: actor_min_distance(grid._coord_idx[origin], u, grid))
    for foe in foes:
        line = drawLine(get_actor_anchor(foe, grid), origin, grid)
        for coord in line[2:-1]:
            if not f.legal_target(actor, grid, name, coord):
                continue
            radius = 4 if name == EXPLODE else 1
            if all(actor_min_distance(grid._coord_idx[coord], a, grid) > radius for a in allies):
                return coord
    return next((c for c in grid._coord_list if f.legal_target(actor, grid, name, c)), None)


def can_sting(actor, target, grid):
    return any(f.nearby(actor, target, grid, weapon.range) for weapon in actor.weaponList)


def options(a, grid):
    if (
        not f.level(a, "hunter")
        or getattr(a, "_slot_spent", False)
        or getattr(a, "active_form", None)
        or f.effect(a, "Rage")
    ):
        return
    for name in TRAPS:
        if name in a.spells and f.slot_for(a, a.spells[name]):
            value = 0 if getattr(a, "concentration_spell", None) else 6 if name == FREEZE else 20
            yield name, "action", value
    if a.hasBonusAction and STING in a.spells and f.slot_for(a, a.spells[STING]) and a.weaponList:
        yield STING, "action", 26


def execute(a, grid, choice):
    from engine import combat

    name = choice.name
    if (
        len(choice.targets) != 1
        or not f.legal_target(a, grid, name, choice.targets[0])
        or not any(n == name and cost == choice.action_type for n, cost, _ in options(a, grid))
    ):
        return False
    coord = choice.targets[0]
    if name == STING:
        target = grid.arrayCenters[coord]
        weapon = next((w for w in a.weaponList if f.nearby(a, target, grid, w.range)), None)
        if not weapon:
            return False
        # Reserve nothing on a miss. The first hit commits both bonus and slot.
        a.sting_pending = True
        try:
            combat.weaponAttack(a, [target], weapon, grid)
        finally:
            a.sting_pending = False
        return True

    spell = combat.spend_spell(a, name)
    if spell is None:
        return False
    if combat._interrupted(a, grid, name, spell):
        return True
    end_concentration(a, grid)
    inside = {t for t in f.units(grid) if actor_min_distance(grid._coord_idx[coord], t, grid) <= 1}
    a.concentration_spell = Trap(name, coord, spell["dc"], inside)
    f.on_cast(a, grid, name, spell["lvl"], [])
    return True


def on_strike(actor, target, weapon, grid, critical, reaction):
    from engine import combat

    if not getattr(actor, "sting_pending", False) or reaction or not actor.hasBonusAction:
        return []
    spell = combat.spend_spell(actor, STING)
    if spell is None:
        return []
    actor.sting_pending = actor.hasBonusAction = False
    if combat._interrupted(actor, grid, STING, spell):
        return []
    f.apply(target, STING, actor, 10, "sting", spell["dc"])
    f.apply(target, "Poisoned", actor, 10, "sting")
    f.on_cast(actor, grid, STING, spell["lvl"], [target])
    return [(sum(rollDice(8 if critical else 4, 6, grid)), "Poison")]


def begin(a, grid):
    trap = getattr(a, "concentration_spell", None)
    if isinstance(trap, Trap):
        trap.rounds_remaining -= 1
        if trap.rounds_remaining <= 0:
            end_concentration(a, grid)
    frozen = f.effect(a, FREEZE)
    if frozen:
        frozen.value = a.speed
        a.speed = 0


def end(a, grid):
    from engine.combat import takeDmg

    for entry in list(getattr(a, "effects", ())):
        if entry.name == FREEZE:
            entry.remaining -= 1
            if entry.remaining <= 0:
                on_damage(a)
        elif entry.name == STING:
            failed = rollSave(a, "Constitution", entry.value, grid)
            if failed:
                takeDmg(entry.source, a, sum(rollDice(2, 6, grid)), grid, "Poison")
            entry.remaining -= 1
            if not failed or entry.remaining <= 0:
                a.effects[:] = [
                    e for e in a.effects if not (e.source is entry.source and e.expiry == "sting")
                ]


def on_damage(target):
    frozen = f.effect(target, FREEZE)
    if frozen:
        target.speed = frozen.value
        target.effects[:] = [e for e in target.effects if e.name != FREEZE]
        if not getattr(target, "restrained", None):
            target.active_conditions.discard("Restrained")


def _push(t, origin, grid):
    if get_size_cat(t) == "Gargantuan":
        return
    anchor = get_actor_anchor(t, grid)
    dx, dy = anchor[0] - origin[0], anchor[1] - origin[1]
    if not (dx or dy):
        return
    # A trigger one hex away sets an exact axis. Snap other angles to the
    # nearest hex direction and stop before a wall or occupied footprint.
    sx, sy = max(
        ((0, 2), (0, -2), (1, 1), (1, -1), (-1, 1), (-1, -1)), key=lambda d: 3 * d[0] * dx + d[1] * dy
    )
    dest = anchor
    for _ in range(4):
        c = (dest[0] + sx, dest[1] + sy)
        if (
            c not in grid._coord_idx
            or not can_place_footprint(c, get_size_cat(t), grid, t)
            or any(x in grid.walls for x in compute_footprint(c, get_size_cat(t), grid))
        ):
            break
        dest = c
    if dest != anchor:
        grid.moveActor(t, dest, budget_hexes=4, movement="forced")


def movement(mover, grid):
    from engine.combat import takeDmg

    for caster in f.units(grid):
        trap = getattr(caster, "concentration_spell", None)
        if not isinstance(trap, Trap):
            continue
        index = grid._coord_idx[trap.coord]
        if actor_min_distance(index, mover, grid) > 1:
            trap.inside.discard(mover)
            continue
        if mover in trap.inside:
            continue
        end_concentration(caster, grid)
        safe_log(f"{mover.name} triggers {trap.spell_name}.", grid)
        if trap.spell_name == FREEZE:
            if rollSave(mover, "Constitution", trap.dc, grid):
                if not f.effect(mover, FREEZE):
                    f.apply(mover, FREEZE, caster, 10, "freeze", mover.speed)
                mover.speed = 0
                if not hasattr(mover, "active_conditions"):
                    mover.active_conditions = set()
                mover.active_conditions.add("Restrained")
            continue
        amount = sum(rollDice(8, 6, grid))
        victims = [t for t in f.units(grid) if t.alive and actor_min_distance(index, t, grid) <= 4]
        for target in victims:
            if rollSave(target, "Dexterity", trap.dc, grid):
                takeDmg(caster, target, amount, grid, "Fire")
                if target.alive:
                    _push(target, trap.coord, grid)
