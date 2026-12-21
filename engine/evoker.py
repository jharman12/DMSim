"""Evoker support choices. Persistent state belongs to the caster or beneficiary."""

from engine import features as f
from engine.dice import rollDice
from engine.persistent import end_concentration
from engine.size_utils import compute_footprint, get_actor_anchor, get_size_cat
from engine.targeting import drawLine
from engine.utils import safe_log

SCALES = "Blistering Scales"
BREATH = "Dream Breath"
BLOSSOM = "Emerald Blossom"
RESCUE = "Rescue"
DILATION = "Time Dilation"
_RULES = {SCALES: (30, "ally"), BREATH: (15, "ally"), BLOSSOM: (60, "point"), RESCUE: (120, "point")}


def target_rule(name):
    return _RULES.get(name)


def _slot(a, name):
    if (
        not f.level(a, "evoker")
        or name not in a.spells
        or getattr(a, "active_form", None)
        or f.effect(a, "Rage")
        or getattr(a, "_slot_spent", False)
    ):
        return None
    level = int(a.spells[name]["lvl"])
    return next((n for n in range(level, 10) if a.spellSlots.get(str(n), 0)), None)


def options(a, grid):
    for name in _RULES:
        if _slot(a, name):
            yield name, "action" if name == BREATH else "bonus_action", 8


def _visible(grid, start, dest):
    return start == dest or not grid.walls or not any(c in grid.walls for c in drawLine(start, dest, grid))


def _in_range(grid, start, dest, feet):
    return (
        start in grid._coord_idx
        and dest in grid._coord_idx
        and grid.distanceCalc(grid._coord_idx[start], grid._coord_idx[dest]) * 5 <= feet
    )


def _passenger(a, grid):
    # The map supplies a single destination. Prioritize the ally with the
    # lowest health fraction and use a stable tie-break for a replayable choice.
    return min(
        (t for t in f.allies(a, grid) if t is not a and t.alive and f.nearby(a, t, grid, 60)),
        key=lambda t: t.health / max(1, t.maxHealth),
        default=None,
    )


def _landing(a, passenger, grid, dest):
    if not passenger:
        return None
    taken = set(compute_footprint(dest, get_size_cat(a), grid))
    blocked = grid.walls | {u.totem.coord for u in f.units(grid) if getattr(u, "totem", None)}
    if any(c in blocked or grid.arrayCenters[c] for c in taken):
        return None
    for index in grid.neighbors(dest):
        point = grid._coord_list[index]
        cells = compute_footprint(point, get_size_cat(passenger), grid)
        if all(c not in taken and c not in blocked and not grid.arrayCenters[c] for c in cells):
            return point
    return None


def legal_target(actor, grid, name, coord):
    origin = get_actor_anchor(actor, grid)
    if not _in_range(grid, origin, coord, _RULES[name][0]) or not _visible(grid, origin, coord):
        return False
    target = grid.arrayCenters[coord]
    if name == RESCUE:
        return _landing(actor, _passenger(actor, grid), grid, coord) is not None
    if name == BLOSSOM:
        return (
            not target
            and coord not in grid.walls
            and not any(getattr(t, "totem", None) and t.totem.coord == coord for t in f.units(grid))
        )
    return bool(
        target
        and target.alive
        and target in f.allies(actor, grid)
        and (name != BREATH or target is not actor)
    )


def _wounded(a, grid):
    return sorted(
        (t for t in f.allies(a, grid) if t.alive and t.health < t.maxHealth),
        key=lambda t: t.health / max(1, t.maxHealth),
    )


def _cone(a, grid, aim):
    start = get_actor_anchor(a, grid)
    dx, dy = aim[0] - start[0], aim[1] - start[1]
    for t in _wounded(a, grid):
        dest = get_actor_anchor(t, grid)
        if t is a or not _in_range(grid, start, dest, 15) or not _visible(grid, start, dest):
            continue
        x, y = dest[0] - start[0], dest[1] - start[1]
        # Doubled-height coordinates, cone width equals distance from origin.
        if 2 * (3**0.5) * abs(dx * y - dy * x) <= 3 * dx * x + dy * y:
            yield t


def _blossom_targets(a, grid, center):
    return [t for t in _wounded(a, grid) if _in_range(grid, center, get_actor_anchor(t, grid), 10)]


def choose_target(actor, grid, name):
    """Return a legal AI target and utility. Zero keeps manual choices available."""
    if name == RESCUE:
        if not _passenger(actor, grid):
            return None, 0
        # Teleporting to a particular position is a tactical user decision.
        return next((c for c in grid.arrayCenters if legal_target(actor, grid, name, c)), None), 0
    if name == BLOSSOM:
        points = (c for c in grid.arrayCenters if legal_target(actor, grid, name, c))
    else:
        points = (get_actor_anchor(t, grid) for t in f.allies(actor, grid))
        points = (c for c in points if legal_target(actor, grid, name, c))
    best, score = None, -1
    for point in points:
        if name == BREATH:
            value = sum(
                min(7, t.maxHealth - t.health) + 100 * (t.health <= 0) for t in _cone(actor, grid, point)
            )
        elif name == BLOSSOM:
            value = sum(
                min(10, t.maxHealth - t.health) + 100 * (t.health <= 0)
                for t in _blossom_targets(actor, grid, point)
            )
        else:
            target = grid.arrayCenters[point]
            value = (
                0
                if ac_bonus(target)
                else 10
                + 5
                * sum(
                    t.alive and t not in f.allies(actor, grid) and f.nearby(t, target, grid, 5)
                    for t in f.units(grid)
                )
            )
        if value > score:
            best, score = point, value
    if name in (SCALES, BLOSSOM) and getattr(actor, "concentration_spell", None):
        score = 0
    return best, max(0, score)


def execute(a, grid, choice):
    from engine.combat import takeHealing
    from model.warcraft_spells import _concentrate

    name = choice.name
    if (
        name not in _RULES
        or len(choice.targets) != 1
        or choice.action_type != ("action" if name == BREATH else "bonus_action")
    ):
        return False
    point = choice.targets[0]
    slot = _slot(a, name)
    if not slot or not legal_target(a, grid, name, point):
        return False
    a.spellSlots[str(slot)] -= 1
    a._slot_spent = True
    if name == BREATH:
        amount = sum(rollDice(2 * (slot - 1), 6, grid))
        for ally in _cone(a, grid, point):
            takeHealing(a, ally, amount, grid, spell=True)
    elif name == RESCUE:
        passenger = _passenger(a, grid)
        landing = _landing(a, passenger, grid, point)
        grid.moveActor(a, point, movement="teleport")
        grid.moveActor(passenger, landing, movement="teleport")
        safe_log(f"{a.name} rescues {passenger.name}.", grid)
    else:
        _concentrate(a, grid, name, 10)
        focus = a.concentration_spell
        if name == SCALES:
            focus.target = grid.arrayCenters[point]
            f.apply(focus.target, SCALES, a, 10, expiry="start", value=slot + 2)
        else:
            focus.center = point
            focus.budget = 20 + 5 * (slot - 3)
    return True


def _scales(target):
    for entry in getattr(target, "effects", ()):
        if entry.name == SCALES and entry.value > 0:
            focus = getattr(entry.source, "concentration_spell", None)
            if getattr(focus, "spell_name", "") == SCALES and focus.target is target:
                return entry
    return None


def ac_bonus(target):
    return int(_scales(target) is not None)


def on_strike(actor, target, weapon, grid, critical, reaction):
    if weapon.attackType == "Melee" and (entry := _scales(target)):
        from engine.combat import takeDmg

        entry.value -= 1
        if not entry.value:
            end_concentration(entry.source, grid)
        takeDmg(entry.source, actor, sum(rollDice(1, 8, grid)), grid, "Fire")
    return []


def mitigate(a, t, grid, damage_type, amount):
    if amount <= 0 or not hasattr(grid, "party") or not t.alive:
        return amount
    for caster in f.allies(t, grid):
        slot = _slot(caster, DILATION)
        if not slot or not f.nearby(caster, t, grid, 60):
            continue
        if not _visible(grid, get_actor_anchor(caster, grid), get_actor_anchor(t, grid)):
            continue
        # Defer serious damage only. Small hits can become much larger debts.
        if getattr(caster, "reaction_mode", "Automatic") != "Ask" and amount < min(
            18, t.health + getattr(t, "temp_hp", 0)
        ):
            continue
        if not f.reaction_allowed(caster, grid, DILATION):
            continue
        caster.reaction = 0
        caster.spellSlots[str(slot)] -= 1
        if getattr(caster, "_taking_turn", False):
            caster._slot_spent = True
        reduction = sum(rollDice(4, 8, grid))
        debt = sum(rollDice(4, 8, grid))
        if not hasattr(t, "effects"):
            t.effects = []
        t.effects.append(f.Effect(DILATION, caster, debt, "manual", value=debt))
        safe_log(f"{caster.name} defers damage on {t.name}. {debt} HP due.", grid)
        return max(0, amount - reduction)
    return amount


def begin(a, grid):
    for entry in list(getattr(a, "effects", ())):
        if entry.name == SCALES and not _scales(a):
            a.effects.remove(entry)


def end(a, grid):
    from engine.combat import takeHealing
    from engine.forms import revert

    focus = getattr(a, "concentration_spell", None)
    if getattr(focus, "spell_name", "") == BLOSSOM:
        for t in _blossom_targets(a, grid, focus.center):
            restored = takeHealing(a, t, min(5, focus.budget), grid, spell=True)
            focus.budget -= restored
            if focus.budget <= 0:
                end_concentration(a, grid)
                break
    for entry in list(getattr(a, "effects", ())):
        if entry.name != DILATION or not a.alive:
            continue
        loss = min(entry.value, sum(rollDice(1, 8, grid)))
        entry.value -= loss
        entry.remaining = entry.value
        if not entry.value:
            a.effects.remove(entry)
        # Loss of HP bypasses temporary HP, resistances and concentration saves.
        a.health = max(0, a.health - loss)
        safe_log(f"{a.name} loses {loss} HP to Time Dilation.", grid)
        if not a.health:
            if a.is_player:
                if "deathSaves" not in a.status:
                    a.status.append("deathSaves")
                    a.cc = []
            else:
                a.alive = False
            revert(a, grid)
            end_concentration(a, grid)
