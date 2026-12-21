"""Use printed saves and unconditional defenses where the catalog provides them.

Legacy opponent facts from SRD 5.1 pp. 302, 306, 312, 354, 400.
Attribution and the exact malformed record guard are in model.srd_scores.
"""

import re

from model.srd_scores import ABILITIES, combat_scores

SAVES = {
    "Mage": {"Intelligence": 6, "Wisdom": 4},
    "Fire Giant": {"Dexterity": 3, "Constitution": 10, "Charisma": 5},
    "Adult Silver Dragon": {"Dexterity": 5, "Constitution": 12, "Wisdom": 6, "Charisma": 10},
}
IMMUNE = {
    "Fire Giant": ["Fire"],
    "Fire Elemental": ["Fire", "Poison"],
    "Ghoul": ["Poison"],
    "Wight": ["Poison"],
    "Adult Silver Dragon": ["Cold"],
}
CONDITIONS = {
    "Ghoul": ["Charmed", "Exhaustion", "Poisoned"],
    "Wight": ["Exhaustion", "Poisoned"],
    "Fire Elemental": [
        "Exhaustion",
        "Grappled",
        "Paralyzed",
        "Petrified",
        "Poisoned",
        "Prone",
        "Restrained",
        "Unconscious",
    ],
}
TYPES = set(
    "Acid Bludgeoning Cold Fire Force Lightning Necrotic Piercing Poison Psychic Radiant Slashing Thunder".split()
)
KEYS = {
    "Damage Immunities": "immunities",
    "Damage Resistances": "resistances",
    "Damage Vulnerabilities": "vulnerabilities",
    "Condition Immunities": "condition_immunities",
}


def prepare(actor, name, data):
    traits = dict(data.get("sheet_traits") or {})
    saves = {}
    if combat_scores(name, data) != data["modDict"]:
        saves.update(SAVES.get(name, {}))
        if name in IMMUNE:
            traits.setdefault("immunities", IMMUNE[name].copy())
        if name in CONDITIONS:
            traits.setdefault("condition_immunities", CONDITIONS[name].copy())
        if name == "Wight":
            traits.setdefault("resistances", ["Necrotic"])
        if name in ("Wight", "Fire Elemental"):
            traits["nonmagical_resistance"] = name
        if name in ("Wight", "Ghoul"):
            actor.creature_type = "Undead"
    block = data.get("statBlock") or ""
    if isinstance(block, str):
        lines = block.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("Saving Throws "):
                for key, num in re.findall(r"\b(STR|DEX|CON|INT|WIS|CHA)\s*([+-]\d+)", line):
                    saves[next(a for a in ABILITIES if a.upper().startswith(key))] = int(num)
            for header, key in KEYS.items():
                if line.startswith(header + " "):
                    part = line[len(header) :].strip()
                    if part.endswith(",") and i + 1 < len(lines):
                        part += " " + lines[i + 1].strip()
                    names = [n.strip().title() for n in part.split(",")]
                    traits.setdefault(
                        key,
                        [n for n in names if n in TYPES or (key == "condition_immunities" and n.isalpha())],
                    )
    if saves:
        traits.setdefault("save_bonuses", saves)
    actor.sheet_traits = traits


def physical_resistance(target, weapon):
    source = getattr(target, "sheet_traits", {}).get("nonmagical_resistance")
    name = weapon.name.lower()
    return bool(
        source
        and "magic" not in name
        and "+" not in name
        and not getattr(weapon, "magical", False)
        and not (source == "Wight" and "silver" in name)
    )
