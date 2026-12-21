"""Quick-build choices are saved. Grants are derived afresh for each new encounter."""

from copy import deepcopy

# A preset is a recommendation, not another level progression.
_GROUPS = {
    "Death Knight": ("Paladin", "Blood|Frost|Unholy", "Oath of the Ebon Blade", "DSS"),
    "Demon Hunter": ("Ranger", "Devourer|Havoc|Vengeance", "Demon Hunter", "BSD"),
    "Druid": ("Druid", "Balance|Feral|Guardian|Restoration", "Stars|Moon|Moon|Land", "BSDH"),
    "Evoker": ("Sorcerer", "Augmentation|Devastation|Preservation", "Draconic Sorcery", "UBH"),
    "Hunter": ("Ranger", "Beast Mastery|Marksmanship|Survival", "Beast Master|Hunter|Beast Master", "SSS"),
    "Mage": ("Wizard", "Arcane|Fire|Frost", "Evoker", "BBC"),
    "Monk": ("Monk", "Brewmaster|Mistweaver|Windwalker", "Mystic Brews|Mercy|Open Hand", "DHS"),
    "Paladin": ("Paladin", "Holy|Protection|Retribution", "Oath of the Holy|Devotion|Vengeance", "HDS"),
    "Priest": ("Cleric", "Discipline|Holy|Shadow", "Discipline|Life|Shadow", "UHB"),
    "Rogue": ("Rogue", "Assassination|Outlaw|Subtlety", "Assassin|Swashbuckler|Soulknife", "SSS"),
    "Shaman": (
        "Barbarian",
        "Elemental|Enhancement|Restoration",
        "Path of the Elements|Path of the Spiritual Guardian|World Tree",
        "BSU",
    ),
    "Warlock": ("Warlock", "Affliction|Demonology|Destruction", "Great Old One|Fiend|Fiend", "CUB"),
    "Warrior": ("Fighter", "Arms|Fury|Protection", "Battle Master|Champion|Battle Master", "SSD"),
}
_ROLES = dict(D="Defender", S="Striker", B="Blaster", C="Controller", H="Healer", U="Support")
PRESETS = {}
for group, (base, specs, subclasses, roles) in _GROUPS.items():
    for index, spec in enumerate(specs.split("|")):
        key = (group + "." + spec).lower().replace(" ", "_")
        PRESETS[key] = dict(
            label=f"{group} — {spec}",
            base=base,
            subclass=subclasses.split("|")[index if "|" in subclasses else 0],
            role=_ROLES[roles[index]],
            group=group,
            spec=spec,
        )

# Always prepared by *class* level. Optional book recommendations stay editable.
_TABLES = {
    "Death Knight": (
        (3, 5, 9, 13, 17),
        {
            "*": "Death Grip|Death and Decay|Summon Undead|Freedom of Movement|Circle of Power",
            "Blood": "Vampiric Blood|Spiritual Weapon|Leeching Strike|Evard's Black Tentacles|Bonestorm",
            "Frost": "Chains of Ice|Frostscythe|Remorseless Winter|Ice Storm|Cone of Cold",
            "Unholy": "Scourge Strike|Ray of Enfeeblement|Bestow Curse|Blight|Contagion",
        },
    ),
    "Demon Hunter": (
        (3, 5, 9, 13, 17),
        {
            "*": "Throw Glaive|Sigil of Flame|Metamorphosis|Chaos Nova|Destructive Wave",
            "Devourer": "Consume Soul|Misty Step|Soul Reap|Collapsing Star|Steel Wind Strike",
            "Havoc": "Fel Rush|Eye Beam|Blink|Fire Shield|Conjure Volley",
            "Vengeance": "Infernal Strike|Fiery Brand|Demon Spikes|Banishment|Sigil of Chains",
        },
    ),
    "Evoker": (
        (3, 5, 7, 9),
        {
            "*": "Chromatic Orb,Dragon's Breath|Fly|Arcane Eye|Summon Dragon",
            "Augmentation": "Ebon Might,Eruption|Blistering Scales|Upheaval|Breath of Eons",
            "Devastation": "Azure Strike,Scorching Ray|Fireball|Emberstorm|Shattering Star",
            "Preservation": "Dream Breath,Living Flame|Emerald Blossom|Time Dilation|Dream Flight",
        },
    ),
    "Paladin": (
        (3, 5, 9, 13, 17),
        {
            "Holy": "Cure Wounds,Healing Word|Lesser Restoration,Prayer of Healing|Dispel Magic,Mass Healing Word|Aura of Life,Death Ward|Greater Restoration,Mass Cure Wounds"
        },
    ),
    "Priest": (
        (3, 5, 7, 9),
        {
            "Discipline": "Arcane Vigor,Guiding Bolt,Magic Weapon,Shield of Faith|Prayer of Mending,Protection from Energy|Guardian of Faith,Stoneskin|Circle of Power,Destructive Wave",
            "Shadow": "Crown of Madness,Dissonant Whispers,Mind Spike,Shadow Word: Pain|Summon Undead,Vampiric Touch|Evard's Black Tentacles,Psychic Horror|Dominate Person,Void Eruption",
        },
    ),
}


def grants(key, level):
    item = PRESETS[key]
    group = item["group"]
    result = ["Rune Strike"] if group == "Death Knight" and level >= 2 else []
    if group == "Hunter":
        result.append("Hunter's Mark")
    levels, columns = _TABLES.get(group, ((), {}))
    for column in ("*", item["spec"]):
        for threshold, entry in zip(levels, columns.get(column, "").split("|")):
            if level >= threshold and entry:
                result.extend(entry.split(","))
    return result


def weapon(name, bonus, dice, reach=5, ranged=False, damage=None):
    count, die = dice.split("d")
    return dict(
        name=name,
        attack_mod=bonus,
        dice_type="d" + die,
        dice_count=int(count),
        range=reach,
        type="Ranged" if ranged else "Melee",
        damage_mod=bonus if damage is None else damage,
    )


_STARTERS = {
    "Ranger": ["Cure Wounds", "Hunter's Mark"],
    "Paladin": ["Bless", "Cure Wounds"],
    "Druid": ["Produce Flame", "Healing Word", "Entangle"],
    "Cleric": ["Sacred Flame", "Healing Word", "Guiding Bolt"],
    "Wizard": ["Fire Bolt", "Magic Missile", "Shield"],
    "Sorcerer": ["Fire Bolt", "Burning Hands"],
    "Warlock": ["Eldritch Blast", "Hex"],
}


def quick_build(key, level):
    item = PRESETS[key]
    base = item["base"]
    if not 1 <= level <= 20:
        raise ValueError("Class level must be 1–20")
    dex = base in ("Monk", "Ranger", "Rogue") or key == "death_knight.frost"
    caster = base in ("Wizard", "Sorcerer", "Cleric", "Druid", "Warlock")
    stats = dict(
        str=10 if dex or caster else 16,
        dex=16 if dex else 14 if caster else 10,
        con=14,
        int=16 if base == "Wizard" else 10,
        wis=16 if base in ("Cleric", "Druid") else 14 if base in ("Ranger", "Monk") else 10,
        cha=16 if base in ("Warlock", "Sorcerer") else 14 if base == "Paladin" else 10,
    )
    die = (
        12
        if base == "Barbarian"
        else 10
        if base in ("Fighter", "Ranger", "Paladin")
        else 6
        if base in ("Wizard", "Sorcerer")
        else 8
    )
    main = (
        weapon("Quarterstaff", 0, "1d6")
        if caster
        else weapon("Shortsword", 3, "1d6")
        if dex
        else weapon("Greatsword", 3, "2d6")
    )
    if key in ("hunter.marksmanship", "hunter.beast_mastery"):
        main = weapon("Longbow", 5 if level >= 2 else 3, "1d8", 150, True, 3)
    defaults = {
        "warrior.arms": ["Battle Shout", "Mortal Strike"],
        "warrior.protection": ["Battle Shout", "Demoralizing Shout", "Warding Maneuver"],
        "warlock.demonology": ["Pact of the Legion"],
        "hunter.marksmanship": ["Archery", "Colossus Slayer"],
    }
    traits = {"feats": defaults[key]} if key in defaults else {}
    if key == "hunter.marksmanship":
        traits["masteries"] = ["Longbow", "Heavy Crossbow"]
        traits["saves"] = ["Strength", "Dexterity"]
    prepared = list(_STARTERS.get(base, []))
    if key == "hunter.marksmanship":
        prepared.append("Ensnaring Strike")
    if item["group"] == "Hunter":
        prepared.extend(
            name
            for required, name in ((1, "Freezing Trap"), (9, "Serpent Sting"), (17, "Explosive Trap"))
            if level >= required
        )
    return dict(
        schema_version=2,
        name="",
        builds={base: key},
        sheet_traits=traits,
        strategy="Balanced",
        speed=30,
        level=level,
        size="Medium",
        ac=13 if caster else 16,
        image="",
        hp=die + 2 + (level - 1) * (die // 2 + 3),
        mods=stats,
        weapons=[main],
        known_spells=prepared,
        **{"class": base},
    )


def _example(name, key, scores, hp, ac, equipment, spells, **traits):
    data = quick_build(key, 5)
    data.update(
        name=name,
        hp=hp,
        ac=ac,
        mods=dict(zip(data["mods"], scores)),
        weapons=equipment,
        known_spells=spells.split("|"),
        sheet_traits=traits,
    )
    return data


# Only combat selections from the supplied sheets. Never inserted into a campaign on startup.
EXAMPLES = {
    d["name"]: d
    for d in (
        _example(
            "Ilnar",
            "evoker.devastation",
            (8, 16, 14, 10, 13, 20),
            39,
            18,
            [weapon("Unarmed Strike", -1, "0d4", damage=0)],
            "Fire Bolt|Message|Shocking Grasp|Mage Hand|Light|Thunderclap|Arcane Pulse|Burning Hands|Detect Magic|Jump|Living Flame|Shield|Misty Step|Flaming Sphere|Arcane Vigor|Gust of Wind|Counterspell",
            resistances=["Lightning"],
            feats=[
                "Hot Streak",
                "Quickened Spell",
                "Transmuted Spell",
                "Blood Elf Lineage",
                "Mark of Storm",
                "Fey Ancestry",
            ],
            saves=["Constitution", "Charisma"],
            immunities=["Magical Sleep"],
        ),
        _example(
            "Dedun",
            "death_knight.unholy",
            (18, 14, 16, 12, 12, 17),
            59,
            18,
            [
                weapon("Lance", 4, "1d10", 10),
                weapon("Magic Halbert", 4, "1d10", 10),
                weapon("Unarmed Strike", 4, "0d4", damage=5),
            ],
            "Command|Shield of Faith|Bless|Frostscythe|Prayer of Healing|Zone of Truth|Find Steed",
            immunities=["Critical Hits"],
            saves=["Wisdom", "Charisma"],
            feats=["Great Weapon Fighting", "Savage Attacker", "Draconic Flight"],
            masteries=["Lance", "Halberd"],
        ),
        _example(
            "Le Stryge",
            "death_knight.blood",
            (18, 9, 12, 12, 12, 15),
            38,
            16,
            [
                weapon("Greatsword", 4, "2d6"),
                weapon("Javelin", 4, "1d6", 30, True),
                weapon("Unarmed Strike", 4, "0d4", damage=5),
            ],
            "Cure Wounds|Shield of Faith|Chains of Ice|Prayer of Healing|Warding Bond|Find Steed",
            saves=["Wisdom", "Charisma"],
            feats=["Great Weapon Fighting", "Savage Attacker", "Draconic Flight"],
            masteries=["Greatsword", "Halberd"],
        ),
        _example(
            "Throbis Warcroft",
            "death_knight.frost",
            (18, 13, 13, 12, 12, 15),
            39,
            11,
            [weapon("Unarmed Strike", 4, "0d4", damage=5)],
            "Shield of Faith|Shining Smite|Aid|Find Steed|Frostscythe|Chains of Ice",
            resistances=["Necrotic"],
            immunities=["Magical Sleep"],
            saves=["Wisdom", "Charisma"],
            feats=["Pack Fighting", "Savage Attacker", "Touch of the Grave", "Will of the Forsaken"],
            masteries=["Shortsword", "Halberd"],
        ),
    )
}
_DRAFT = "Marksmanship Hunter (draft)"
EXAMPLES[_DRAFT] = dict(quick_build("hunter.marksmanship", 5), name=_DRAFT)


def selections(record):
    classes = record["class"]
    if isinstance(classes, str):
        classes = {classes: int(record["level"])}
    for base, key in sorted(record.get("builds", {}).items()):
        if base in classes and key in PRESETS and PRESETS[key]["base"] == base:
            yield key, int(classes[base])


def preview(record):
    lines = []
    for key, level in selections(record):
        preset = PRESETS[key]
        lines.append(f"{preset['label']} · {preset['base']} {level} · {preset['subclass']}")
        if level < 3:
            lines.append("Subclass unlocks at 3. Early replacements still apply.")
        if key.startswith("death_knight."):
            cha = (int(record["mods"]["cha"]) - 10) // 2
            lines.append(f"Undead · Death Coil {max(1, cha + 1)}d8 · no Lay on Hands")
            if level >= 3:
                items = [
                    w["name"]
                    for w in record["weapons"]
                    if w["type"] == "Melee" and w["name"] != "Unarmed Strike"
                ]
                rune = record.get("sheet_traits", {}).get("rune_weapon") or next(iter(items), None)
                lines.append("Rune weapon: " + (rune if rune in items else "none — check equipment"))
        names = grants(key, level)
        if key.startswith("death_knight.") and level >= 3:
            from engine.hero_classes import grants_for
            from types import SimpleNamespace

            names = grants_for(
                SimpleNamespace(rune_weapon=rune if rune in items else None), key, level, names
            )
        if names:
            lines.append("Always prepared: " + ", ".join(names))
    return "\n".join(lines + coverage(record))


CASTERS = {
    "Bard": "Charisma",
    "Paladin": "Charisma",
    "Sorcerer": "Charisma",
    "Warlock": "Charisma",
    "Ranger": "Wisdom",
    "Cleric": "Wisdom",
    "Druid": "Wisdom",
    "Wizard": "Intelligence",
    "Artificer": "Intelligence",
}


def spell_limit(base, level):
    if base not in CASTERS:
        return -1
    if base in ("Ranger", "Paladin", "Artificer"):
        return (level + 3) // 4
    return min(5 if base == "Warlock" else 9, (level + 1) // 2)


def resolve(actor, record, catalog):
    """Resolve combat metadata, preserving explicit empty preparations in v2."""
    actor.builds = dict(selections(record))
    from model.warcraft_spells import SPELLS, SUPPLEMENT

    groups = {PRESETS[k]["group"] for k in actor.builds}
    catalog = {
        **catalog,
        **SUPPLEMENT,
        **{name: data for name, data in SPELLS.items() if data["group"] in groups},
    }
    actor.sheet_traits = deepcopy(record.get("sheet_traits", {}))
    actor.starting_resources = dict(record.get("starting_resources", {}))
    from engine.features import reset

    reset(actor)
    actor.role = record.get("role") or next((PRESETS[k]["role"] for k in actor.builds), "Balanced")
    actor.strategy = record.get("strategy", "Balanced")
    actor.reaction_mode = record.get("reaction_mode", "Automatic")
    actor.speed = actor.maxSpeed = int(record.get("speed", 30))
    actor.known_spells = set(record["known_spells"]) if "known_spells" in record else None
    actor.granted_spells = {}
    actor.manual_spells = set()
    for key, level in actor.builds.items():
        from engine.hero_classes import grants_for

        names = grants_for(actor, key, level, grants(key, level))
        actor.granted_spells.update(dict.fromkeys(names, PRESETS[key]["base"]))
    actor.spells = {}
    for name in sorted(
        set(actor.granted_spells) | (set(catalog) if actor.known_spells is None else actor.known_spells)
    ):
        spell = catalog.get(name)
        if not spell:
            actor.manual_spells.add(name)
            continue
        sources = [
            base
            for base, level in actor.classes.items()
            if base in spell["classes"] and spell["lvl"] <= spell_limit(base, level)
        ]
        source = actor.granted_spells.get(name)
        if not source and sources:
            source = min(sources, key=lambda b: (-actor.classes[b], b))
        if not source:
            if actor.known_spells is not None:
                actor.manual_spells.add(name)
            continue
        mod = actor.proficiency + (actor.modDict[CASTERS[source]] - 10) // 2
        resolved = dict(spell, source=source, dc=8 + mod, attack_mod=mod)
        if name in ("Cure Wounds", "Healing Word"):
            resolved["dice"] = ["2d8" if name == "Cure Wounds" else "2d4", str(mod - actor.proficiency)]
        if name in (
            "Fire Bolt",
            "Shocking Grasp",
            "Ray of Frost",
            "Sacred Flame",
            "Produce Flame",
            "Wrath",
            "Thunderclap",
        ):
            count = 1 + sum(actor.lvl >= threshold for threshold in (5, 11, 17))
            resolved["dice"] = [str(count) + "d" + spell["dice"][0].split("d")[-1]]
        actor.spells[name] = resolved
        if (spell["combat"] != "y" or spell.get("manual")) and name not in (
            "Hunter's Mark",
            "Ensnaring Strike",
            "Shining Smite",
            "Warding Bond",
            "Rune Strike",
            "Vampiric Blood",
            "Shield",
            "Scourge Strike",
            "Misty Step",
            "Freezing Trap",
            "Explosive Trap",
            "Serpent Sting",
            "Dream Breath",
            "Blistering Scales",
            "Emerald Blossom",
            "Rescue",
            "Time Dilation",
            "Leeching Strike",
            "Infernal Strike",
            "Tranquility",
            "Tree of Life",
            "Innervate",
            "Guided Prayer",
            "Divine Shield",
        ):
            actor.manual_spells.add(name)
    if actor.builds.get("druid.feral", 0) >= 3 or actor.builds.get("druid.guardian", 0) >= 3:
        actor.manual_spells.difference_update(("Feral Prowl", "Roar of Ursoc"))
    from engine import evoker, death_knight

    evoker.prepare(actor)
    death_knight.prepare(actor)
    if any(k.startswith("death_knight.") for k in actor.builds):
        actor.manual_spells.discard("Summon Undead")
        if record.get("sheet_traits", {}).get("steed"):
            actor.manual_spells.discard("Find Steed")
    actor.coverage_notes = coverage(record)


def coverage(record):
    notes = []
    for key, n in selections(record):
        if key.startswith("death_knight."):
            if n >= 5:
                notes.append("Check weapon masteries. Select a steed only if already summoned.")
            if n >= 3 and not any(
                w["type"] == "Melee" and w["name"] != "Unarmed Strike" for w in record["weapons"]
            ):
                notes.append("Missing rune weapon. Check equipment and AC.")
        elif key in ("hunter.beast_mastery", "hunter.survival", "warlock.demonology"):
            notes.append("Companion stats and movement are approximate.")
        elif key.startswith("evoker."):
            notes.append("Check metamagic and lineage selections under sheet traits.")
        elif key.startswith("hunter.marksmanship"):
            notes.append("Assumes Archery and Colossus Slayer. Verify equipment and feats.")
        else:
            notes.append(PRESETS[key]["label"] + " uses partial subclass automation.")
    return notes
