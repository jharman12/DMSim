"""Combat follow-ups shared by campaign profiles and the manual action panel."""

from engine import features as f
from engine import enfeeblement
from engine.persistent import end_concentration
from engine.size_utils import get_actor_anchor
from model.warcraft_spells import _concentrate

BOND = "Warding Bond"
SHINE = "Shining Smite"
WEAPON = "Spiritual Weapon"
SWING = "Move and strike · Spiritual Weapon"
SNARE = "Ensnaring Strike"


def bonded(target, grid):
    link = f.effect(target, BOND)
    if link and (link.source.health <= 0 or not f.nearby(link.source, target, grid, 60)):
        target.effects.remove(link)
        return None
    return link


def check_links(mover, grid):
    for t in f.units(grid):
        if t is mover or f.effect(t, BOND, mover):
            bonded(t, grid)


def options(a, grid):
    yield from enfeeblement.options(a, grid)
    focus = getattr(a, "concentration_spell", None)
    if getattr(focus, "spell_name", "") == WEAPON and hasattr(focus, "position"):
        yield SWING, "bonus_action", 10
    if getattr(a, "_slot_spent", False):
        return
    if BOND in a.spells and a.spellSlots.get("2") and not any(f.effect(t, BOND, a) for t in f.units(grid)):
        yield BOND, "action", 8 if a.health > a.maxHealth // 2 else 0
    if not a.hasBonusAction:
        return
    for name, tier, style in ((SHINE, "2", "Melee"), (SNARE, "1", "Ranged")):
        if name in a.spells and a.spellSlots.get(tier):
            weapon = next((w for w in a.weaponList if w.attackType == style), None)
            if weapon:
                yield (
                    name,
                    "action",
                    (19 if name == SHINE and not getattr(a, "rune_weapon", None) and not focus else 6),
                )


def rule(name):
    if name in enfeeblement.SPELLS:
        return (60, "enemy")
    return {BOND: (5, "ally"), SWING: (25, "enemy"), SHINE: (10, "enemy"), SNARE: (150, "enemy")}.get(name)


def legal(a, grid, name, target):
    if name in enfeeblement.SPELLS:
        return enfeeblement.legal(a, grid, name, target)
    if name == BOND:
        return target is not a and target in f.allies(a, grid) and f.nearby(a, target, grid, 5)
    if target in f.allies(a, grid) or target.health <= 0:
        return False
    if name == SWING:
        origin = getattr(a.concentration_spell, "position", None)
        if origin not in grid._coord_idx:
            return False
        from engine.targeting import drawLine

        dest = get_actor_anchor(target, grid)
        return origin == dest or (
            grid.distanceCalc(grid._coord_idx[origin], grid._coord_idx[dest]) <= 5
            and not any(c in grid.walls for c in drawLine(origin, dest, grid))
        )
    style = "Melee" if name == SHINE else "Ranged"
    return any(w.attackType == style and f.nearby(a, target, grid, w.range) for w in a.weaponList)


def execute(a, grid, name, target):
    if name in enfeeblement.SPELLS:
        return enfeeblement.execute(a, grid, name, target)
    from engine import combat

    if name == BOND:
        spell = combat.spend_spell(a, name)
        if not spell:
            return False
        if combat._interrupted(a, grid, name, spell):
            return True
        for t in f.units(grid):
            link = f.effect(t, BOND)
            if link and (t in (a, target) or link.source in (a, target)):
                t.effects.remove(link)
        f.apply(target, BOND, a, 600)
    elif name == SWING:
        from model.warcraft_spells import _rays
        from engine.targeting import drawLine

        origin = a.concentration_spell.position
        dest = get_actor_anchor(target, grid)
        if grid.distanceCalc(grid._coord_idx[origin], grid._coord_idx[dest]) > 1:
            path = [c for c in drawLine(origin, dest, grid) if c not in (origin, dest)]
            if path:
                a.concentration_spell.position = path[-1]
        _rays(a, grid, WEAPON, a.spells[WEAPON], [target], False)
    else:
        style = "Melee" if name == SHINE else "Ranged"
        weapon = next(
            w for w in a.weaponList if w.attackType == style and f.nearby(a, target, grid, w.range)
        )
        a.strike_option = name
        try:
            combat.weaponAttack(a, [target], weapon, grid)
        finally:
            a.strike_option = None
    return True


def on_strike(a, target, grid, critical, reaction):
    from engine import combat

    name = getattr(a, "strike_option", None)
    if reaction or name not in (SHINE, SNARE) or not a.hasBonusAction:
        return []
    spell = combat.spend_spell(a, name)
    if not spell:
        return []
    a.hasBonusAction = False
    if combat._interrupted(a, grid, name, spell):
        return []
    _concentrate(a, grid, name, 10)
    if name == SHINE:
        f.apply(target, name, a, 10, "concentration")
        return [(sum(f.rollDice(4 if critical else 2, 6, grid)), "Radiant")]
    failed = f.rollSave(target, "Strength", spell["dc"], grid)
    if failed and getattr(target, "size", "") in ("Large", "Huge", "Gargantuan"):
        failed = f.rollSave(target, "Strength", spell["dc"], grid)
    if failed:
        if "Restrained" in getattr(target, "sheet_traits", {}).get("condition_immunities", ()):
            end_concentration(a, grid)
            return []
        target.restrained = ["Strength", spell["dc"]]
        f.apply(target, name, a, 10, "concentration")
    else:
        end_concentration(a, grid)
    return []


def begin(actor, grid):
    enfeeblement.begin(actor, grid)
    from engine import combat

    link = f.effect(actor, SNARE)
    if link:
        if getattr(actor, "restrained", None):
            combat.takeDmg(link.source, actor, sum(f.rollDice(1, 6, grid)), grid, "Piercing")
        else:
            end_concentration(link.source, grid)
