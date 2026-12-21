"""Dedun's save-based control options, with target-relative timing."""

from engine import features as f
from engine.dice import rollDice, rollSave
from engine.persistent import end_concentration
from engine.size_utils import get_actor_anchor
from engine.targeting import drawLine
from model.warcraft_spells import _concentrate

RAY = "Ray of Enfeeblement"
GROVEL = "Command: Grovel"
NEXT = "Enfeebled attack"
SPELLS = {RAY: RAY, GROVEL: "Command"}


def options(a, grid):
    if not f.level(a, "death_knight"):
        return
    if getattr(a, "_slot_spent", False) or getattr(a, "active_form", None) or f.effect(a, "Rage"):
        return
    for name, spell in SPELLS.items():
        if spell in a.spells and f.slot_for(a, a.spells[spell]):
            score = 10 if name == GROVEL else 0 if getattr(a, "concentration_spell", None) else 9
            yield name, "action", score


def legal(actor, grid, name, target):
    if (
        not target
        or target in f.allies(actor, grid)
        or not target.alive
        or target.health <= 0
        or not f.nearby(actor, target, grid, 60)
    ):
        return False
    return not grid.walls or not any(
        c in grid.walls
        for c in drawLine(get_actor_anchor(actor, grid), get_actor_anchor(target, grid), grid)
    )


def _failed(t, ability, dc, grid):
    if not rollSave(t, ability, dc, grid):
        return False
    if getattr(t, "legRes", 0):
        t.legRes -= 1
        return False
    return True


def execute(a, grid, name, t):
    from engine import combat

    if not legal(a, grid, name, t) or not any(n == name for n, _, _ in options(a, grid)):
        return False
    spell_name = SPELLS[name]
    spell = combat.spend_spell(a, spell_name)
    if not spell:
        return False
    if combat._interrupted(a, grid, spell_name, spell):
        return True
    if name == GROVEL:
        if _failed(t, "Wisdom", spell["dc"], grid):
            f.apply(t, GROVEL, a, 1, "target_start")
        return True
    _concentrate(a, grid, RAY, 10)
    focus = a.concentration_spell
    focus.target = t
    failed = _failed(t, "Constitution", spell["dc"], grid)
    if not failed:
        focus.remaining = 1
    f.apply(t, RAY if failed else NEXT, a, focus.remaining, "start", spell["dc"])
    return True


def _active(entry, t):
    focus = getattr(entry.source, "concentration_spell", None)
    return getattr(focus, "spell_name", None) == RAY and getattr(focus, "target", None) is t


def begin(actor, grid):
    actor.groveling = False
    for entry in list(getattr(actor, "effects", ())):
        if entry.name == GROVEL:
            actor.effects.remove(entry)
            # Stand only at the start of the following turn.
            actor.groveling = True
            actor.speed = 0
            actor.hasAction = actor.hasBonusAction = False
            f.apply(actor, "Prone", actor, 2)
        elif entry.name in (RAY, NEXT) and not _active(entry, actor):
            actor.effects.remove(entry)


def end(actor, grid):
    actor.groveling = False
    for entry in list(getattr(actor, "effects", ())):
        if (
            entry.name == RAY
            and _active(entry, actor)
            and not _failed(actor, "Constitution", entry.value, grid)
        ):
            end_concentration(entry.source, grid)
            if entry in actor.effects:
                actor.effects.remove(entry)


def weakened(actor):
    return any(e.name == RAY and _active(e, actor) for e in getattr(actor, "effects", ()))


def next_attack(actor):
    affected = False
    for entry in list(getattr(actor, "effects", ())):
        if entry.name == NEXT and _active(entry, actor):
            actor.effects.remove(entry)
            entry.source.concentration_spell = None
            affected = True
    return affected


def strength_attack(actor, weapon):
    if not weakened(actor):
        return False
    # Imported weapons store a bonus rather than the attack's ability.
    ability = getattr(weapon, "ability", None)
    if ability:
        return ability == "Strength"
    finesse = any(k in weapon.name.lower() for k in ("rapier", "dagger", "shortsword", "scimitar", "whip"))
    if finesse and actor.modDict["Dexterity"] > actor.modDict["Strength"]:
        return False
    return weapon.attackType == "Melee" or any(
        k in weapon.name.lower() for k in ("javelin", "handaxe", "spear")
    )


def penalty(actor, grid):
    return sum(rollDice(1, 8, grid)) if weakened(actor) else 0
