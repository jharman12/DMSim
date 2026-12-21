"""Chapter 1 combat catalog. Manual entries are visible but never autocast."""

SPELLS = {}
SUPPLEMENT = {}


def _add(
    group,
    name,
    level,
    feet,
    effect="",
    dice="",
    roll="",
    area="",
    *,
    time="Action",
    duration="Instantaneous",
    concentration=False,
    note="",
    manual=False,
    classes=None,
):
    attack = roll in ("Ranged", "Melee")
    table = SUPPLEMENT if classes else SPELLS
    table[name] = dict(
        group=group,
        lvl=level,
        time="1 " + time,
        duration=duration,
        range=f"{feet} ft" if feet else "0",
        area=area,
        effect=effect,
        dice=[dice],
        uniqueDice="n",
        concentration="Y" if concentration else "",
        attack=roll if attack else "",
        save=roll + " Save" if roll and not attack else "",
        classes=classes or _BASE[group],
        combat="n" if manual else "y",
        manual=note,
    )


_BASE = {
    "Death Knight": "Paladin",
    "Demon Hunter": "Ranger",
    "Druid": "Druid",
    "Evoker": "Sorcerer",
    "Hunter": "Ranger",
    "Mage": "Wizard",
    "Paladin": "Paladin",
    "Priest": "Cleric",
    "Warlock": "Warlock",
}

_add("Death Knight", "Bonestorm", 5, 0, "Necrotic", "4d8", "Constitution", "sphere 10 ft")
_add("Death Knight", "Chains of Ice", 1, 30, "Cold", "1d10", "Dexterity")
_add("Death Knight", "Death and Decay", 2, 60, "Necrotic", "2d6", "Wisdom", "sphere 20 ft")
_add("Death Knight", "Death Grip", 1, 30, "", "", "Strength", time="Bonus Action")
_add("Death Knight", "Frostscythe", 2, 0, "Cold", "3d8", "Constitution", "cone 20 ft")
_add(
    "Death Knight",
    "Leeching Strike",
    3,
    0,
    time="Bonus Action",
    manual=True,
    note="After a melee hit add 3d8 Necrotic and heal 3d4.",
)
_add("Death Knight", "Remorseless Winter", 3, 0, "Cold", "6d6", "Constitution", "sphere 30 ft")
_add(
    "Death Knight",
    "Rune Strike",
    1,
    0,
    time="Bonus Action",
    manual=True,
    note="Use the Rune Strike feature after a melee hit.",
)
_add(
    "Death Knight",
    "Scourge Strike",
    1,
    0,
    time="Bonus Action",
    duration="1 minute",
    manual=True,
    note="After a melee hit add 2d6 Necrotic. Constitution save against Poisoned, repeat at turn end.",
)
_add(
    "Death Knight",
    "Vampiric Blood",
    1,
    0,
    duration="1 minute",
    concentration=True,
    manual=True,
    note="Concentrate for +10 maximum HP and 1d6 extra healing per recovery.",
)
_add(
    "Demon Hunter",
    "Chaos Nova",
    4,
    0,
    "Force",
    "2d6",
    "Wisdom",
    "sphere 20 ft",
    note="Apply Stunned on a failed Wisdom save through your next turn.",
)
_add("Demon Hunter", "Collapsing Star", 4, 60, "Force", "4d12", "Constitution", "sphere 20 ft")
_add("Demon Hunter", "Consume Soul", 1, 60, "Force", "4d4", "Constitution")
_add("Demon Hunter", "Demon Spikes", 3, 0, "Healing", "2", time="Bonus Action", duration="1 minute")
_add(
    "Demon Hunter",
    "Eye Beam",
    2,
    0,
    "Force",
    "3d6",
    "Dexterity",
    "cone 15 ft",
    duration="1 minute",
    concentration=True,
    note="The initial cone and concentration are tracked. Resolve later Magic actions manually.",
)
_add(
    "Demon Hunter", "Fel Rush", 1, 0, "Healing", "1", note="Resolve damage to unattended objects manually."
)
_add("Demon Hunter", "Fiery Brand", 2, 30, "Fire", "3d10", "Wisdom", duration="1 minute")
_add(
    "Demon Hunter",
    "Infernal Strike",
    1,
    0,
    manual=True,
    note="Leap up to 30 ft and resolve Fire damage and compelled attacks on landing.",
)
_add(
    "Demon Hunter",
    "Metamorphosis",
    3,
    0,
    "Healing",
    "5",
    time="Bonus Action",
    duration="1 minute",
    note="Uses your specialization. Apply the Devourer minimum die to Force effects outside this spell list manually.",
)
_add(
    "Demon Hunter",
    "Sigil of Chains",
    5,
    90,
    "Force",
    "5d6",
    "Dexterity",
    "sphere 20 ft",
    duration="1 round",
    note="Resolve the pull, restraint or slow manually.",
)
_add("Demon Hunter", "Sigil of Flame", 2, 90, "Fire", "2d8", "Constitution")
_add("Demon Hunter", "Soul Reap", 3, 60, "Force", "6d6", "Ranged")
_add(
    "Demon Hunter",
    "Throw Glaive",
    1,
    60,
    "Slashing",
    "1d8",
    "Ranged",
    note="On hit the glaive automatically bounces to the nearest different enemy within 30 ft.",
)
_add(
    "Druid",
    "Feral Prowl",
    2,
    0,
    time="Bonus Action",
    duration="1 minute",
    manual=True,
    note="Wild Shape with temporary invisibility.",
)
_add("Druid", "Innervate", 5, 30, manual=True, note="Give one level 4 slot and recover one Wild Shape use.")
_add(
    "Druid",
    "Moonfire",
    1,
    60,
    "Radiant",
    "2d8",
    "Dexterity",
    time="Bonus Action",
    duration="1 round",
    note="On a failed save track light and visibility.",
)
_add("Druid", "Regrowth", 3, 120, "Healing", "3d8", duration="1 minute", concentration=True)
_add(
    "Druid",
    "Roar of Ursoc",
    2,
    0,
    time="Bonus Action",
    duration="1 round",
    manual=True,
    note="Wild Shape with an adjacent attack penalty against other targets.",
)
_add(
    "Druid",
    "Starfall",
    4,
    120,
    "Radiant",
    "7d8",
    "Dexterity",
    "sphere 30 ft",
    duration="1 round",
    note="Track the cylinder and subsequent entry or end-turn damage.",
)
_add(
    "Druid",
    "Tranquility",
    6,
    0,
    duration="1 minute",
    concentration=True,
    manual=True,
    note="Track the physical resistance aura and bonus action healing.",
)
_add(
    "Druid",
    "Tree of Life",
    8,
    0,
    time="Bonus Action",
    duration="1 minute",
    manual=True,
    note="Apply Tree form, defenses, healing and casting bonuses.",
)
_add("Druid", "Wrath", 0, 60, "Lightning", "1d8", "Ranged")
_add("Evoker", "Azure Strike", 1, 60, "Force", "2d6", "Ranged", duration="1 round")
_add("Evoker", "Azure Sweep", 6, 0, "Force", "7d8", "Constitution", "sphere 30 ft", duration="1 minute")
_add(
    "Evoker",
    "Blistering Scales",
    3,
    30,
    time="Bonus Action",
    duration="1 minute",
    concentration=True,
    manual=True,
    note="Track five scales, +1 AC and melee retaliation.",
)
_add(
    "Evoker",
    "Breath of Eons",
    4,
    0,
    "Healing",
    "1",
    duration="1 minute",
    concentration=True,
    note="Flight uses ground hexes. Resolve elevation manually.",
)
_add("Evoker", "Dream Breath", 2, 0, manual=True, note="Heal chosen creatures in a 15 ft cone for 2d6.")
_add(
    "Evoker",
    "Dream Flight",
    5,
    0,
    "Healing",
    "1",
    duration="1 minute",
    concentration=True,
    note="Flight uses ground hexes. Resolve elevation manually.",
)
_add("Evoker", "Ebon Might", 1, 0, "Healing", "1d4", area="sphere 10 ft")
_add(
    "Evoker",
    "Emberstorm",
    4,
    60,
    "Fire",
    "6d8",
    "Constitution",
    "sphere 20 ft",
    note="Track burning for 1d8 Fire each turn.",
)
_add(
    "Evoker",
    "Emerald Blossom",
    3,
    60,
    time="Bonus Action",
    duration="1 minute",
    concentration=True,
    manual=True,
    note="Track 5 HP pulses within 10 ft of the bulb, up to 20 HP total.",
)
_add(
    "Evoker",
    "Eruption",
    2,
    60,
    "Fire",
    "3d8",
    "Dexterity",
    "sphere 20 ft",
    note="Track difficult terrain until the end of your next turn.",
)
_add(
    "Evoker",
    "Lay Waste",
    7,
    0,
    "Fire",
    "12d6",
    "Dexterity",
    "line 120 ft",
    note="Resolve the second 5 ft strip of the line and teleport manually.",
)
_add("Evoker", "Living Flame", 1, 60, "Fire", "2d8", "Ranged")
_add("Evoker", "Rescue", 5, 120, time="Bonus Action", manual=True, note="Teleport with a willing creature.")
_add("Evoker", "Shattering Star", 5, 90, "Force", "10d8", "Ranged")
_add(
    "Evoker",
    "Time Dilation",
    4,
    60,
    time="Reaction",
    manual=True,
    note="Reduce damage by 4d8 and track delayed HP loss separately.",
)
_add(
    "Evoker",
    "Upheaval",
    4,
    90,
    "Fire",
    "3d8",
    "Dexterity",
    "sphere 20 ft",
    note="Resolve vertical displacement, falling and difficult terrain manually.",
)
_add(
    "Hunter",
    "Explosive Trap",
    5,
    60,
    duration="1 minute",
    concentration=True,
    manual=True,
    note="Place a hidden explosive trap and track its trigger.",
)
_add(
    "Hunter",
    "Freezing Trap",
    1,
    60,
    duration="1 minute",
    concentration=True,
    manual=True,
    note="Place a hidden freezing trap and track its trigger.",
)
_add(
    "Hunter",
    "Serpent Sting",
    3,
    0,
    time="Bonus Action",
    duration="1 minute",
    manual=True,
    note="Apply Poison damage and the ongoing effect after a qualifying hit.",
)
_add(
    "Mage",
    "Combustion",
    6,
    0,
    "Healing",
    "3d8",
    duration="1 minute",
    note="Resolve light and visibility manually.",
)
_add(
    "Mage",
    "Flurry",
    3,
    120,
    "Cold",
    "3d6",
    "Ranged",
    note="All three shards aim at one target by default. Resolve critical restraint manually.",
)
_add(
    "Mage",
    "Frost Nova",
    1,
    0,
    "Cold",
    "2d6",
    "Constitution",
    "sphere 15 ft",
    note="On a failed save apply Restrained through the end of your next turn.",
)
_add(
    "Mage",
    "Mass Polymorph",
    9,
    0,
    duration="1 hour",
    concentration=True,
    manual=True,
    note="Track eligible targets and Beast substitutions.",
)
_add(
    "Paladin",
    "Consecration",
    2,
    0,
    "Healing",
    "1d8",
    duration="1 minute",
    concentration=True,
    note="Apply difficult terrain to Fiends and Undead manually.",
)
_add(
    "Paladin",
    "Divine Shield",
    4,
    0,
    time="Reaction",
    duration="1 round",
    manual=True,
    note="React to damage to prevent it and suspend movement penalties.",
)
_add(
    "Paladin",
    "Guided Prayer",
    3,
    0,
    time="Reaction",
    manual=True,
    note="React while Bloodied to heal and grant advantage on the next attack.",
)
_add(
    "Priest",
    "Apotheosis",
    9,
    0,
    "Healing",
    "1",
    time="Bonus Action",
    duration="1 minute",
    note="Flight uses ground hexes. Empowerment automates Cure Wounds, Healing Word and Guiding Bolt only.",
)
_add("Priest", "Holy Nova", 4, 0, "Radiant", "5d6", "Constitution", "sphere 30 ft")
_add("Priest", "Prayer of Mending", 3, 60, "Healing", "1d8", duration="1 minute")
_add(
    "Priest",
    "Psychic Horror",
    4,
    30,
    "Psychic",
    "2d10",
    "Wisdom",
    note="Apply Frightened and Stunned on failed save and repeat saves each turn.",
)
_add("Priest", "Shadow Word: Pain", 1, 60, "Psychic", "1d10", "Wisdom", duration="1 minute")
_add(
    "Priest",
    "Void Eruption",
    5,
    120,
    "Necrotic",
    "5d6",
    "Constitution",
    "sphere 20 ft",
    time="Bonus Action",
    duration="1 minute",
    concentration=True,
    note="Resolve the bonus bolts and shadow invisibility manually.",
)
_add("Warlock", "Curse of Agony", 2, 30, "Psychic", "1d4", "Constitution", duration="1 minute")
_add(
    "Warlock",
    "Hand of Gul'dan",
    3,
    120,
    "Fire",
    "2d8",
    "Dexterity",
    "sphere 20 ft",
    duration="1 minute",
    concentration=True,
    note="Resolve later zone entry and end-turn effects manually.",
)
_add(
    "Warlock",
    "Rain of Fire",
    3,
    120,
    "Fire",
    "3d8",
    "Dexterity",
    "sphere 20 ft",
    duration="1 minute",
    concentration=True,
    note="Resolve subsequent cylinder movement, pulses and attack bonuses manually.",
)
_add("", "Shocking Grasp", 0, 5, "Lightning", "1d8", "Melee", classes="Sorcerer, Wizard")
_add(
    "",
    "Chromatic Orb",
    1,
    90,
    "Fire",
    "3d8",
    "Ranged",
    classes="Sorcerer, Wizard",
    note="Defaults to Fire. Resolve other damage types and leaps manually.",
)
_add(
    "",
    "Dragon's Breath",
    2,
    5,
    classes="Sorcerer, Wizard",
    concentration=True,
    duration="1 minute",
    manual=True,
    note="Track the chosen damage type and repeated breath actions.",
)
_add(
    "",
    "Hunter's Mark",
    1,
    90,
    classes="Ranger",
    time="Bonus Action",
    concentration=True,
    duration="1 hour",
    manual=True,
    note="Use the Hunter’s Mark feature.",
)
_add(
    "",
    "Shining Smite",
    2,
    0,
    note="Select the attack to spend the bonus action and slot on a hit.",
    classes="Paladin",
    time="Bonus Action",
    concentration=True,
    duration="1 minute",
    manual=True,
)
_add(
    "",
    "Arcane Vigor",
    2,
    0,
    classes="Sorcerer, Wizard",
    time="Bonus Action",
    manual=True,
    note="Spend Hit Dice for healing.",
)


# Sheet spells whose generic entry cannot express the actual attack or target count.
_add("", "Scorching Ray", 2, 120, "Fire", "2d6", "Ranged", classes="Sorcerer, Wizard")
SUPPLEMENT["Scorching Ray"]["dice"] *= 3
_add(
    "",
    "Thunderclap",
    0,
    0,
    "Thunder",
    "1d6",
    "Constitution",
    "sphere 5 ft",
    classes="Bard, Druid, Sorcerer, Warlock, Wizard, Artificer",
)
_add(
    "",
    "Spiritual Weapon",
    2,
    60,
    "Force",
    "1d8",
    "Melee",
    time="Bonus Action",
    concentration=True,
    duration="1 minute",
    classes="Cleric",
)
_add(
    "", "Bless", 1, 30, "Healing", "1d4", classes="Cleric, Paladin", concentration=True, duration="1 minute"
)
_add(
    "",
    "Shield of Faith",
    1,
    60,
    "Healing",
    "2",
    classes="Cleric, Paladin",
    time="Bonus Action",
    concentration=True,
    duration="10 minutes",
)
_add("", "Aid", 2, 30, "Healing", "5", classes="Bard, Cleric, Paladin, Ranger", duration="8 hours")
_add(
    "",
    "Misty Step",
    2,
    0,
    time="Bonus Action",
    classes="Sorcerer, Warlock, Wizard",
    manual=True,
    note="Choose a visible, empty destination within 30 ft.",
)
_add(
    "",
    "Counterspell",
    3,
    60,
    time="Reaction",
    classes="Sorcerer, Warlock, Wizard",
    manual=True,
    note="Uses your reaction policy against levelled spells. Resolve cantrip interrupts manually.",
)
_add(
    "",
    "Warding Bond",
    2,
    5,
    note="Use the Warding Bond feature with an adjacent ally wearing the paired ring.",
    classes="Cleric, Paladin",
    duration="1 hour",
    manual=True,
)


_add("", "Ensnaring Strike", 1, 0, classes="Ranger", time="Bonus Action", manual=True,
     concentration=True, duration="1 minute", note="Select the ranged attack to ensnare on hit.")


def _pull(actor, target, grid):
    """Forced movement on the straight hex line, respecting walls and footprints."""
    from engine.size_utils import get_actor_anchor, get_size_cat, compute_footprint, can_place_footprint
    from engine.targeting import drawLine
    from engine.features import nearby

    if nearby(actor, target, grid, 5):
        return
    start, end = get_actor_anchor(target, grid), get_actor_anchor(actor, grid)
    size = get_size_cat(target)
    destination = None
    for coord in drawLine(start, end, grid)[1:-1]:
        if any(c in grid.walls for c in compute_footprint(coord, size, grid)):
            break
        if can_place_footprint(coord, size, grid, target):
            destination = coord
    if destination is not None:
        grid.repositionActor(target, destination)


def _damage(actor, spell, grid, critical=False):
    from engine import combat, features
    from engine.dice import rollDice

    if spell["effect"] == "Force" and features.effect(actor, "Metamorphosis: Devourer"):
        count, die = map(int, spell["dice"][0].split("d"))
        return sum(max(3, v) for v in rollDice(count * (2 if critical else 1), die, grid))
    return combat._roll_spell(spell, grid, critical)


def _rays(actor, grid, name, spell, targets, innate):
    from engine import combat, features
    from engine.dice import rollDice

    damaged = []
    if name in ("Flurry", "Scorching Ray") and targets:
        targets = [targets[i % len(targets)] for i in range(3)]
    elif name == "Azure Strike" and len(targets) > 1:
        targets = targets[:2] if features.nearby(*targets[:2], grid, 30) else targets[:1]
    else:
        targets = targets[:1]
    if name == "Scorching Ray":
        spell = dict(spell, dice=["2d6"])
    for target in targets:
        if name == "Living Flame" and target in features.allies(actor, grid):
            combat.takeHealing(actor, target, sum(rollDice(2, 6, grid)), grid, spell=True)
            continue
        natural = combat.attack_roll(
            actor, grid, advantage=bool(innate or features.effect(actor, "Combustion") or features.effect(target,"Shining Smite"))
        )
        modifier = spell["attack_mod"]
        if features.effect(actor, "Bless"):
            modifier += sum(rollDice(1, 4, grid))
        if not combat._attack_hits(target, natural, modifier, grid):
            continue
        critical = natural == 20 and combat._can_crit(target)
        multiplier = 2 if critical else 1
        if name == "Soul Reap":
            dice = rollDice(6 * multiplier, 6, grid)
            pending = dice.count(6)
            for _ in range(spell["attack_mod"] - actor.proficiency):
                if not pending:
                    break
                extra = rollDice(1, 6, grid)[0]
                dice.append(extra)
                pending -= int(extra != 6)
            if features.effect(actor, "Metamorphosis: Devourer"):
                dice = [max(3, v) for v in dice]
            damage = sum(dice)
        else:
            damage = _damage(actor, spell, grid, critical)
        if name == "Spiritual Weapon":
            damage += spell["attack_mod"] - actor.proficiency
        extras = []
        if name == "Throw Glaive":
            if len(targets) == 1:
                from engine.size_utils import actor_to_actor_distance

                enemies = [
                    u
                    for u in features.units(grid)
                    if u is not target
                    and u not in features.allies(actor, grid)
                    and u.health > 0
                    and features.nearby(u, target, grid, 30)
                ]
                if enemies:
                    targets.append(min(enemies, key=lambda u: actor_to_actor_distance(u, target, grid)))
            extras.append((sum(rollDice(multiplier, 8, grid)), "Fire"))
        if spell.get("source") == "Ranger":
            from engine.hero_classes import torment

            extras.extend(torment(actor, target, grid))
        if features.effect(actor, "Ebon Might"):
            extras.append((sum(rollDice(multiplier, 4, grid)), "Force"))
        if features.effect(target, "Death and Decay", actor):
            extras.append((sum(rollDice(multiplier, 6, grid)), "Necrotic"))
        if combat.takeDmg(actor, target, damage, grid, spell["effect"], extras=extras, attack=True):
            damaged.append(target)
        if name == "Azure Strike":
            features.apply(target, name, actor, 1, "target_end")
        elif name == "Shocking Grasp":
            features.apply(target, name, actor, 1, "start")
        elif name == "Shattering Star":
            features.apply(target, name, actor, 1, "start")
        elif name == "Wrath":
            features.apply(target, name, actor, 2, "end", 10)
    return damaged


def empower(actor, name, spell):
    """Apotheosis modifies effects without changing the paid slot or the sheet."""
    from engine.features import effect

    bonus = {"Cure Wounds": "2d8", "Healing Word": "2d4", "Guiding Bolt": "1d6"}
    if name not in bonus or not effect(actor, "Apotheosis"):
        return spell
    steps = max(0, min(2, 9 - spell["lvl"]))
    return dict(spell, dice=[*spell["dice"], *([bonus[name]] * steps)])


def resolve_spell(actor, grid, choice, spell, targets):
    """Run after payment and movement. The engine handles ordinary spells."""
    from engine import combat, features
    from engine.dice import rollDice, rollSave

    name = choice.name
    if not spell.get("group") and not (name in SUPPLEMENT and "source" in spell):
        return False
    innate = spell.get("source") == "Sorcerer" and features.effect(actor, "Innate Sorcery")
    dc = spell["dc"]
    damaged = []
    if name in ("Dream Flight", "Breath of Eons", "Apotheosis"):
        if name != "Apotheosis":
            _concentrate(actor, grid, name, 10)
        features.apply(actor, name, actor, 10, "start")
        speed = 90 if name == "Apotheosis" else 60
        actor.speed += max(0, speed - actor.maxSpeed)
    elif name == "Demon Spikes" or name == "Combustion":
        features.apply(actor, name, actor, 10)
    elif name == "Consecration":
        _concentrate(actor, grid, name, 10)
        features.apply(actor, name, actor, 10, "start")
    elif name == "Metamorphosis":
        spec = next(k.split(".")[1] for k in actor.builds if k.startswith("demon_hunter."))
        form = name + ": " + spec.title()
        if spec == "vengeance" and not features.effect(actor, form):
            actor.maxHealth += 5
            actor.health += 5
        features.apply(actor, form, actor, 10)
    elif name == "Fel Rush":
        actor.speed += 30
        features.apply(actor, name, actor, 1, "end", dc)
    elif name == "Regrowth":
        _concentrate(actor, grid, name, 10)
        spell_state = actor.concentration_spell
        spell_state.target = targets[0]
        spell_state.restored = combat.takeHealing(
            actor, targets[0], sum(rollDice(3, 8, grid)), grid, spell=True
        )
        if spell_state.restored >= 24:
            actor.concentration_spell = None
    elif name in ("Hand of Gul'dan", "Rain of Fire", "Void Eruption", "Eye Beam", "Chaos Nova"):
        if spell["concentration"]:
            _concentrate(actor, grid, name, 10)
        damage = _damage(actor, spell, grid)
        extra = sum(rollDice(2, 8, grid)) if name == "Hand of Gul'dan" else 0
        for target in targets:
            if name == "Chaos Nova" and target in features.allies(actor, grid):
                continue
            failed = rollSave(target, spell["save"].split()[0], dc, grid)
            if name == "Chaos Nova" and failed:
                from engine.utils import safe_log

                safe_log(
                    f"{target.name} failed Chaos Nova. Apply Stunned through the end of {actor.name}’s next turn.",
                    grid,
                )
            scale = 1 if failed or name == "Chaos Nova" else 2
            if combat.takeDmg(
                actor,
                target,
                damage // scale,
                grid,
                spell["effect"],
                extras=[(extra // scale, "Necrotic")] if extra else [],
            ):
                damaged.append(target)
    elif name in ("Bless", "Aid", "Shield of Faith"):
        from engine.size_utils import actor_to_actor_distance

        allies = features.allies(actor, grid)
        selected = [a for a in targets if a in allies]
        if name in ("Bless", "Aid"):
            others = [
                a for a in allies if a not in selected and a.alive and features.nearby(actor, a, grid, 30)
            ]
            selected.extend(sorted(others, key=lambda a: actor_to_actor_distance(actor, a, grid)))
        if name == "Aid":
            for ally in selected[:3]:
                if not features.effect(ally, name):
                    ally.maxHealth += 5
                    ally.health += 5
                features.apply(ally, name, ally, 4800, "start", 5)
        else:
            duration = 10 if name == "Bless" else 100
            _concentrate(actor, grid, name, duration)
            for ally in selected[: 3 if name == "Bless" else 1]:
                features.apply(ally, name, actor, duration, "start")
    elif name == "Thunderclap":
        damage = _damage(actor, spell, grid)
        for target in features.units(grid):
            if target is actor or not features.nearby(actor, target, grid, 5):
                continue
            if rollSave(target, "Constitution", dc, grid):
                if combat.takeDmg(actor, target, damage, grid, "Thunder"):
                    damaged.append(target)
    elif name in (
        "Living Flame",
        "Azure Strike",
        "Flurry",
        "Throw Glaive",
        "Soul Reap",
        "Shattering Star",
        "Wrath",
        "Scorching Ray",
        "Shocking Grasp",
        "Spiritual Weapon",
    ):
        if name == "Spiritual Weapon":
            _concentrate(actor, grid, name, 10)
            from engine.size_utils import get_actor_anchor
            if targets:
                actor.concentration_spell.position = get_actor_anchor(targets[0], grid)
        damaged = _rays(actor, grid, name, spell, targets, innate)
    elif name == "Ebon Might":
        for ally in features.allies(actor, grid):
            if features.nearby(actor, ally, grid, 10):
                features.apply(ally, name, actor, 2)
    elif name == "Prayer of Mending":
        if targets:
            features.apply(targets[0], name, actor, 10, "start", 5)
    elif name == "Holy Nova":
        damage = sum(rollDice(5, 6, grid))
        healing = sum(rollDice(3, 6, grid))
        for target in features.units(grid):
            if not features.nearby(actor, target, grid, 30):
                continue
            if target in features.allies(actor, grid):
                combat.takeHealing(actor, target, healing, grid, spell=True)
            else:
                failed = rollSave(target, "Constitution", dc, grid)
                if combat.takeDmg(actor, target, damage if failed else damage // 2, grid, "Radiant"):
                    damaged.append(target)
    elif name == "Curse of Agony":
        for target in targets[:1]:
            failed = rollSave(target, "Constitution", dc, grid)
            if combat.takeDmg(actor, target, sum(rollDice(1, 4, grid)), grid, "Psychic"):
                damaged.append(target)
            if failed:
                features.apply(target, name, actor, 10, "target_end", 6)
    elif name == "Upheaval":
        fire = sum(rollDice(3, 8, grid))
        stone = sum(rollDice(1, 12, grid))
        for target in targets:
            divisor = 1 if rollSave(target, "Dexterity", dc, grid) else 2
            if combat.takeDmg(
                actor, target, fire // divisor, grid, "Fire", extras=[(stone // divisor, "Bludgeoning")]
            ):
                damaged.append(target)
    elif name == "Death Grip":
        if targets and rollSave(targets[0], "Strength", dc, grid):
            _pull(actor, targets[0], grid)
    elif name in (
        "Chains of Ice",
        "Frostscythe",
        "Death and Decay",
        "Bonestorm",
        "Remorseless Winter",
        "Consume Soul",
        "Shadow Word: Pain",
        "Fiery Brand",
        "Sigil of Flame",
        "Moonfire",
        "Collapsing Star",
        "Azure Sweep",
        "Frost Nova",
    ):
        if name == "Bonestorm":
            combat.takeHealing(actor, actor, sum(rollDice(4, 6, grid)), grid, spell=True)
        damage = _damage(actor, spell, grid)
        if name == "Shadow Word: Pain":
            damage += spell["attack_mod"] - actor.proficiency
        for target in targets:
            if name in ("Remorseless Winter", "Collapsing Star", "Azure Sweep", "Frost Nova"):
                if target in features.allies(actor, grid):
                    continue
            if name == "Bonestorm" and target is actor:
                continue
            failed = rollSave(target, spell["save"].split()[0], dc, grid)
            actual = combat.takeDmg(actor, target, damage if failed else damage // 2, grid, spell["effect"])
            if actual:
                damaged.append(target)
            if name == "Remorseless Winter":
                features.apply(target, name, actor, 1, "target_end")
            elif name == "Sigil of Flame":
                features.apply(target, name, actor, 1, "trigger", dc)
            elif failed:
                if name in ("Fiery Brand", "Shadow Word: Pain"):
                    features.apply(target, name, actor, 10, "target_end", dc)
                elif name == "Moonfire":
                    features.apply(target, name, actor, 1, "target_end")
                elif name == "Azure Sweep":
                    features.apply(target, name, actor, 10, "target_end", 20)
                elif name in ("Chains of Ice", "Frostscythe"):
                    features.apply(target, name, actor, 10 if name == "Frostscythe" else 1, "target_end")
                elif name == "Death and Decay":
                    features.apply(target, name, actor, 2)
                elif name == "Consume Soul":
                    features.temporary(actor, actual // 2, name)
    else:
        return False
    features.on_cast(actor, grid, name, spell["lvl"], damaged)
    return True


def _concentrate(actor, grid, name, turns):
    from engine.persistent import end_concentration
    from types import SimpleNamespace

    end_concentration(actor, grid)
    actor.concentration_spell = SimpleNamespace(
        spell_name=name, effect="", remaining=turns, chapter_spell=True
    )


def turn_start(actor, grid):
    """Trigger current target effects before the target's actions."""
    concentration = getattr(actor, "concentration_spell", None)
    if getattr(concentration, "chapter_spell", False):
        from engine.persistent import end_concentration

        concentration.remaining -= 1
        if concentration.remaining <= 0:
            end_concentration(actor, grid)
    from engine import combat, features
    from engine.dice import rollDice, rollSave

    if features.effect(actor, "Apotheosis"):
        actor.speed = max(actor.speed, 90)
    elif features.effect(actor, "Dream Flight") or features.effect(actor, "Breath of Eons"):
        actor.speed = max(actor.speed, 60)
    consecration = features.effect(actor, "Consecration")
    if consecration and getattr(concentration, "spell_name", "") != "Consecration":
        actor.effects.remove(consecration)
    if (
        getattr(concentration, "spell_name", "") == "Regrowth"
        and concentration.remaining > 0
        and concentration.target in features.units(grid)
    ):
        concentration.restored += combat.takeHealing(
            actor, concentration.target, sum(rollDice(1, 8, grid)), grid, spell=True
        )
        if concentration.restored >= 24:
            actor.concentration_spell = None
    if hasattr(grid, "party"):
        for caster in features.units(grid):
            focus = getattr(caster, "concentration_spell", None)
            if (
                getattr(focus, "spell_name", "") == "Consecration"
                and actor not in features.allies(caster, grid)
                and features.nearby(caster, actor, grid, 15)
            ):
                combat.takeDmg(caster, actor, sum(rollDice(1, 8, grid)), grid, "Radiant")
    for entry in list(getattr(actor, "effects", ())):
        if not actor.alive:
            break
        if entry.name == "Shadow Word: Pain":
            combat.takeDmg(entry.source, actor, sum(rollDice(1, 10, grid)), grid, "Psychic")
        elif entry.name == "Sigil of Flame":
            damage = sum(rollDice(1, 8, grid))
            for unit in list(features.units(grid)):
                if features.nearby(actor, unit, grid, 10) and rollSave(
                    unit, "Constitution", entry.value, grid
                ):
                    combat.takeDmg(entry.source, unit, damage, grid, "Fire")
            actor.effects.remove(entry)
        elif entry.name in ("Wrath", "Azure Sweep"):
            actor.speed = max(0, actor.speed - entry.value)


def turn_end(actor, grid):
    from engine import combat
    from engine.dice import rollDice, rollSave

    for entry in list(getattr(actor, "effects", ())):
        if entry.name == "Metamorphosis: Vengeance" and entry.remaining == 1:
            reset_spells(actor)
        elif entry.name == "Combustion":
            from engine import features

            damage = sum(rollDice(3, 8, grid))
            for target in features.units(grid):
                if target not in features.allies(actor, grid) and features.nearby(actor, target, grid, 5):
                    combat.takeDmg(actor, target, damage, grid, "Fire")
        elif entry.name == "Aid" and entry.remaining == 1:
            actor.maxHealth -= entry.value
            actor.health = min(actor.maxHealth, actor.health)
        elif entry.name == "Moonfire":
            combat.takeDmg(entry.source, actor, sum(rollDice(1, 8, grid)), grid, "Radiant")
        elif entry.name == "Curse of Agony":
            dc = entry.source.spells[entry.name]["dc"]
            failed = rollSave(actor, "Constitution", dc, grid)
            damage = sum(rollDice(1, entry.value, grid))
            combat.takeDmg(entry.source, actor, damage, grid, "Psychic")
            if failed:
                entry.value = min(12, entry.value + 2)
            else:
                actor.effects.remove(entry)
        elif entry.name in ("Fiery Brand", "Shadow Word: Pain"):
            if not rollSave(actor, "Wisdom", entry.value, grid):
                actor.effects.remove(entry)


def after_damage(actor, target, grid):
    """Bounce a ward to the most injured nearby ally, up to five activations."""
    from engine import combat, features
    from engine.dice import rollDice

    for ward in list(getattr(target, "effects", ())):
        if ward.name != "Prayer of Mending":
            continue
        target.effects.remove(ward)
        caster = ward.source
        spell = caster.spells[ward.name]
        amount = sum(rollDice(1, 8, grid)) + spell["attack_mod"] - caster.proficiency
        combat.takeHealing(caster, target, amount, grid, spell=True)
        if ward.value <= 1:
            continue
        others = [
            a
            for a in features.allies(target, grid)
            if a is not target and a.alive and features.nearby(target, a, grid, 30)
        ]
        if others:
            ally = min(others, key=lambda a: a.health / a.maxHealth)
            features.apply(ally, ward.name, caster, ward.remaining, ward.expiry, ward.value - 1)


def on_hit(actor, target, weapon, grid, critical):
    """Melee reactions caused by form and spike spells."""
    from engine import combat, features
    from engine.dice import rollDice

    bonus = []
    if weapon.attackType == "Melee":
        if features.effect(target, "Demon Spikes") and features.nearby(actor, target, grid, 5):
            combat.takeDmg(target, actor, 10, grid, "Piercing")
        if features.effect(actor, "Metamorphosis: Havoc"):
            bonus.append((sum(rollDice(2 if critical else 1, 6, grid)), "Fire"))
    return bonus


def reset_spells(actor):
    """Remove form-granted maximum HP before resetting a reused character."""
    from engine.features import effect

    form = effect(actor, "Metamorphosis: Vengeance")
    if form:
        actor.maxHealth -= 5
        actor.health = min(actor.maxHealth, actor.health)
        actor.effects.remove(form)


def movement(actor, grid):
    """Apply proximity effects at most once per moving turn per creature."""
    from engine import combat, features
    from engine.dice import rollDice, rollSave

    flight = getattr(getattr(actor, "concentration_spell", None), "spell_name", "")
    if flight in ("Dream Flight", "Breath of Eons"):
        healing = flight == "Dream Flight"
        marker = flight + " visit"
        for target in features.units(grid):
            if (
                target is actor
                or not target.alive
                or features.effect(target, marker, actor)
                or (target in features.allies(actor, grid)) != healing
                or not features.nearby(actor, target, grid, 5)
            ):
                continue
            features.apply(target, marker, actor, 1)
            if healing:
                combat.takeHealing(actor, target, sum(rollDice(5, 4, grid)), grid, spell=True)
            else:
                features.apply(target, "Temporal Wounds", actor, 1, "start")
    rush = features.effect(actor, "Fel Rush")
    if not rush:
        return
    for target in features.units(grid):
        if (
            target is actor
            or not target.alive
            or features.effect(target, "Fel Rush hit", actor)
            or not features.nearby(actor, target, grid, 5)
        ):
            continue
        features.apply(target, "Fel Rush hit", actor, 1)
        failed = rollSave(target, "Dexterity", rush.value, grid)
        damage = sum(rollDice(2, 6, grid))
        combat.takeDmg(actor, target, damage if failed else damage // 2, grid, "Fire")
