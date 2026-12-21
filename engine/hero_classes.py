"""Death Knight and Demon Hunter rules from chapter 1, pp. 6-7 and 14."""

from engine import death_knight, features as f
from engine.dice import rollDice, rollSave
from engine.size_utils import get_actor_anchor, get_actor_footprint_coords
from engine.targeting import drawLine
from engine.utils import safe_log


MASTERY = "Runic Mastery"
ASPECT = "Aspect of the Horsemen"
FROST = "Runic Mastery (Frost)"
GLAIVE = "Warglaive Mastery"


def grants_for(actor, key, level, names):
    """Only the shared column is always prepared without an inscribed weapon."""
    if key.startswith("death_knight.") and not getattr(actor, "rune_weapon", None):
        common = {
            "Rune Strike",
            "Death Grip",
            "Death and Decay",
            "Summon Undead",
            "Freedom of Movement",
            "Circle of Power",
        }
        return [name for name in names if name in common]
    return names


def reset(a):
    dk = f.level(a, "death_knight")
    if dk:
        if f.trained(a, death_knight.FLIGHT):
            a.resource_max[death_knight.FLIGHT] = 1
        mount = getattr(a, "sheet_traits", {}).get("steed")
        if dk >= 5 and (mount is True or str(mount).strip().lower() == "undead"):
            from engine.steeds import STRIDE

            a.resource_max[STRIDE] = 1
        a.mounted = a.phasing = False
        a.fly_speed = 0
        a.undead_spirit = None
        a.unholy_turn = None
        a.light_weapon = None
    if dk >= 15:
        a.resource_max[MASTERY] = 1
    if dk >= 20:
        a.resource_max[ASPECT] = 1
    a.torment_turn = None
    hunter = f.level(a, "demon_hunter")
    if hunter >= 3:
        a.blindsight = max(10, getattr(a, "blindsight", 0))
    if hunter >= 18:
        a.truesight = max(30, getattr(a, "truesight", 0))


def ready(a, grid):
    if f.level(a, "demon_hunter") >= 15 and not a.resources.get("Soul Fragments"):
        a.resources["Soul Fragments"] = 1
        safe_log(f"{a.name} regains a Soul Fragment at initiative.", grid)


def target_rule(name):
    if death_knight.target_rule(name):
        return death_knight.target_rule(name)
    return {ASPECT: (0, "self"), FROST: (30, "enemy"), GLAIVE: (60, "enemy")}.get(name)


def _mastery(a, rune):
    return (
        f.level(a, "death_knight") >= 15
        and getattr(a, "rune_weapon", None)
        and (f.level(a, "death_knight." + rune) or f.effect(a, ASPECT))
        and (a.resources.get(MASTERY) or (f.effect(a, ASPECT) and a.spellSlots.get("4")))
    )


def _invoke(a, power):
    # Refresh and immediately spend the restored use. This never casts a spell.
    if f.spend(a, power):
        return True
    slot = "4" if power == MASTERY else "5"
    if not a.spellSlots.get(slot):
        return False
    a.spellSlots[slot] -= 1
    return True


def runic_power(actor, target, grid):
    if f.effect(actor, ASPECT):
        selected = actor.sheet_traits.get("runic_power", "").lower()
        if selected in ("frost", "blood", "unholy"):
            return selected
        if actor.health < actor.maxHealth:
            return "blood"
        return "frost"
    return next((r for r in ("blood", "frost", "unholy") if f.level(actor, "death_knight." + r)), None)


def disadvantage(actor, target):
    return any(
        entry.name == "Hunter's Mark"
        and entry.source is not target
        and f.level(entry.source, "demon_hunter") >= 7
        for entry in getattr(actor, "effects", ())
    )


def torment(actor, target, grid):
    if (
        f.level(actor, "demon_hunter") < 7
        or not f.effect(target, "Hunter's Mark", actor)
        or getattr(actor, "torment_turn", None) == getattr(grid, "turn_serial", 0)
    ):
        return []
    actor.torment_turn = getattr(grid, "turn_serial", 0)
    if actor.sheet_traits.get("torment") == "Aura of Pain":
        f.apply(target, "Aura of Pain", actor, 2)
        return []
    return [(sum(rollDice(1, 8, grid)), "Fire")]


def options(a, grid):
    yield from death_knight.options(a, grid)
    if _mastery(a, "frost"):
        yield FROST, "action", 26
    if (
        f.level(a, "death_knight") >= 20
        and not f.effect(a, ASPECT)
        and (a.resources.get(ASPECT) or a.spellSlots.get("5"))
    ):
        yield ASPECT, "bonus_action", 40
    if f.level(a, "demon_hunter") >= 11 and a.resources.get("Soul Fragments"):
        yield GLAIVE, "bonus_action", 9


def _visible(start, end, grid):
    return not getattr(grid, "walls", None) or not any(c in grid.walls for c in drawLine(start, end, grid))


def _cone(actor, aim, grid):
    """Thirty-foot cone. Doubled-height coordinates have horizontal scale sqrt(3)."""
    origin = get_actor_anchor(actor, grid)
    ox, oy = origin
    dx, dy = aim[0] - ox, aim[1] - oy
    for target in f.units(grid):
        if target is actor or not target.alive:
            continue
        for point in get_actor_footprint_coords(target, grid):
            if grid.distanceCalc(grid._coord_idx[origin], grid._coord_idx[point]) > 6:
                continue
            x, y = point[0] - ox, point[1] - oy
            forward = 3 * dx * x + dy * y
            # The width is the distance from the origin, so half-width is 1/2.
            if forward > 0 and 12 * (dx * y - dy * x) ** 2 <= forward**2 and _visible(origin, point, grid):
                yield target
                break


def _frost(actor, grid, aim):
    from engine.combat import resolve_strike, takeDmg

    dc = 8 + actor.proficiency + f.stat(actor, "Charisma")
    amount = sum(rollDice(8, 6, grid))
    for target in list(_cone(actor, aim, grid)):
        failed = rollSave(target, "Dexterity", dc, grid)
        takeDmg(actor, target, amount if failed else amount // 2, grid, "Cold")
    # Only one attack was replaced. Prefer the aimed target for the remainder.
    primary = grid.arrayCenters.get(aim)
    foes = [t for t in f.units(grid) if t not in f.allies(actor, grid)]
    foes.sort(key=lambda t: t is not primary)
    for _ in range(actor.twoAttacks):
        pair = next(
            (
                (t, w)
                for t in foes
                if t.alive and actor.health > 0
                for w in actor.weaponList
                if f.nearby(actor, t, grid, w.range)
            ),
            None,
        )
        if pair:
            resolve_strike(actor, *pair, grid)


def execute(a, grid, choice):
    if (
        not any(choice.name == name and choice.action_type == cost for name, cost, _ in options(a, grid))
        or len(choice.targets) != 1
        or not f.legal_target(a, grid, choice.name, choice.targets[0])
    ):
        return False
    if death_knight.target_rule(choice.name):
        return death_knight.execute(a, grid, choice)
    aim = choice.targets[0]
    if choice.name == ASPECT and _invoke(a, ASPECT):
        f.apply(a, ASPECT, a, 100)
        return True
    if choice.name == FROST and _invoke(a, MASTERY):
        _frost(a, grid, aim)
        return True
    if choice.name == GLAIVE and f.spend(a, "Soul Fragments"):
        from dataclasses import replace
        from model.warcraft_spells import SPELLS, resolve_spell

        mod = a.proficiency + f.stat(a, "Wisdom")
        spell = dict(SPELLS["Throw Glaive"], attack_mod=mod, dc=8 + mod, source="Ranger")
        return resolve_spell(a, grid, replace(choice, name="Throw Glaive"), spell, [grid.arrayCenters[aim]])
    return False


def on_hit(a, t, grid):
    """Blood mastery loses HP directly. Temporary HP and resistance do not absorb it."""
    if not hasattr(grid, "party"):
        return 0
    for knight in f.allies(t, grid):
        if (
            knight is t
            or not _mastery(knight, "blood")
            or not knight.reaction
            or not f.nearby(knight, t, grid, 10)
            or not _visible(get_actor_anchor(knight, grid), get_actor_anchor(t, grid), grid)
            or not f.reaction_allowed(knight, grid, "Runic Mastery (Blood)")
            or not _invoke(knight, MASTERY)
        ):
            continue
        knight.reaction = 0
        lost = f.level(knight, "death_knight")
        knight.health = max(0, knight.health - lost)
        safe_log(f"{knight.name} loses {lost} HP to protect {t.name} with Runic Mastery.", grid)
        if knight.health == 0:
            from engine.persistent import end_concentration

            end_concentration(knight, grid)
            knight.cc = []
            if "deathSaves" not in knight.status:
                knight.status.append("deathSaves")
        return lost
    return 0
