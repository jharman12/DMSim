"""Configure map targeting for weapons and player or monster spells."""
import re


def _hexes(description):
    distance = re.search(r"\d+", str(description))
    return int(distance.group()) // 5 if distance else 0


def configure_preview(view, actor, name, *, bonus=False):
    view.spellAreaType = view.spellRange = view.spellDistance = None
    view.spell_centers = []
    view.spell_tree = None
    view.spell_index = []
    from engine.evoker import base_spell
    entry = actor.spells.get(base_spell(name))
    if entry is not None:
        spell = entry[1] if isinstance(entry, list) else entry
        area = (spell.get("area") or "").lower()
        shape = next((kind for kind in ("cone", "sphere", "line", "square")
                      if kind in area), "single")
        view.spellAreaType = shape
        view.spellDistance = 0 if shape == "single" else _hexes(area)
        if shape in ("line", "cone"):
            return
        view.spellRange = _hexes(spell.get("range"))
    elif not bonus:
        weapon = next((item for item in actor.weaponList if item.name == name), None)
        if weapon is not None:
            view.spellAreaType = "single"
            view.spellDistance = 0
            view.spellRange = weapon.range / 5
    if view.spellRange is not None:
        view.calcSpellLimit(view.spellRange)
