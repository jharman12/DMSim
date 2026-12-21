"""Evoker support choices. Persistent state belongs to the caster or beneficiary."""

from dataclasses import replace

from engine import features as f
from engine.dice import rollDice, rollSave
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
ELEMENTS = ("Acid", "Cold", "Fire", "Lightning", "Poison", "Thunder")
SP = "Sorcery Points"
CREATION = {1: (2, 2), 2: (3, 3), 3: (5, 5), 4: (7, 6), 5: (9, 7)}
_CREATE = {f"Create Spell Slot {tier}": tier for tier in CREATION}
_EXHALE = "Exhale Dragon's Breath"
_RAM = "Move Flaming Sphere"
_GUST = "Redirect Gust of Wind"
_SPECIAL = {
    "Arcane Vigor": (0, "self"),
    "Detect Magic": (0, "self"),
    "Gust of Wind": (60, "enemy"),
    "Jump": (5, "ally"),
    "Fly": (5, "ally"),
    "Dragon's Breath": (5, "ally"),
    _EXHALE: (15, "enemy"),
    _RAM: (600, "point"),
    _GUST: (60, "enemy"),
    **{name: (0, "self") for name in _CREATE},
}
_ACTIONS = {"Gust of Wind", "Fly", "Detect Magic", _EXHALE}


def pools(a, pools):
    level = f.level(a, "evoker")
    if not level:
        return
    feats = a.sheet_traits.get("feats", ())
    a.created_slots = {}
    if level >= 5:
        pools["Sorcerous Restoration"] = 1
    pools["Evoker Hit Dice"] = level
    if "Blood Elf Lineage" in feats:
        if level >= 3:
            pools["Detect Magic"] = 1
        if level >= 5:
            pools["Arcane Vigor"] = 1
    if level >= 3 and "Mark of Storm" in feats:
        pools["Gust of Wind"] = 1


def rest(a, long=False):
    if long and hasattr(a, "created_slots"):
        a.created_slots.clear()
    level = f.level(a, "evoker")
    if (
        not long
        and level >= 5
        and a.resources[SP] < a.resource_max[SP]
        and f.spend(a, "Sorcerous Restoration")
    ):
        a.resources[SP] = min(a.resource_max[SP], a.resources[SP] + level // 2)


def convert_slot(actor, tier):
    if (
        not f.level(actor, "evoker")
        or tier not in range(1, 10)
        or not actor.spellSlots.get(str(tier))
        or not actor.resource_max.get(SP)
        or actor.resources[SP] >= actor.resource_max[SP]
    ):
        return False
    actor.spellSlots[str(tier)] -= 1
    actor.resources[SP] = min(actor.resource_max[SP], actor.resources[SP] + tier)
    return True


def prepare(actor):
    if not f.level(actor, "evoker"):
        return
    if "Mark of Storm" in actor.sheet_traits.get("feats", ()):
        for name in ("Thunderclap", "Gust of Wind"):
            if name in actor.spells:
                actor.spells[name]["source"] = "Mark of Storm"
    if "Blood Elf Lineage" in actor.sheet_traits.get("feats", ()) and "Arcane Pulse" in (
        actor.known_spells or ()
    ):
        mod = actor.proficiency + f.stat(actor, "Charisma")
        actor.spells["Arcane Pulse"] = {
            "source": "Blood Elf Lineage",
            "lvl": 0,
            "combat": "y",
            "time": "1 Action",
            "duration": "1 round",
            "range": "0",
            "area": "sphere 10 ft",
            "effect": "Force",
            "dice": ["1d8"],
            "attack": "",
            "save": "Constitution Save",
            "dc": 8 + mod,
            "attack_mod": mod,
            "classes": "Sorcerer",
            "concentration": "",
            "uniqueDice": "n",
        }
    actor.manual_spells.difference_update(
        set(actor.spells) & (set(_SPECIAL) | {"Counterspell", "Chromatic Orb", "Arcane Pulse"})
    )


def base_spell(name):
    if not isinstance(name, str):
        return name
    if name.startswith("Chromatic Orb · ") and name.rsplit(" · ", 1)[1] in ELEMENTS:
        return "Chromatic Orb"
    if name.startswith("Quickened "):
        return name[10:]
    if name.startswith("Transmuted ") and " · " in name:
        return name[11:].split(" · ", 1)[0]
    return name


def variant(name):
    return base_spell(name) != name


def _variants(a, choice):
    if (
        not f.level(a, "evoker")
        or choice.name not in a.spells
        or (choice.type not in ("Sdmg", "cc", "heal") and choice.name not in _ACTIONS)
        or getattr(a, "active_form", None)
        or f.effect(a, "Rage")
    ):
        return
    spell = a.spells[choice.name]
    cost = a.resources.get(SP, 0)
    feats = a.sheet_traits.get("feats", ())
    if (
        cost >= 2
        and "Quickened Spell" in feats
        and spell.get("time") == "1 Action"
        and not getattr(a, "_slot_spent", False)
    ):
        yield replace(choice, name="Quickened " + choice.name, action_type="bonus_action")
    if choice.name == "Chromatic Orb":
        for element in ELEMENTS:
            if element != spell["effect"]:
                yield replace(choice, name=f"Chromatic Orb · {element}", mod=choice.mod * 0.8)
    elif cost and "Transmuted Spell" in feats and spell.get("effect") in ELEMENTS:
        for element in ELEMENTS:
            if element != spell["effect"]:
                score = choice.mod * (1.12 if element == "Fire" and "Hot Streak" in feats else 0.75)
                yield replace(choice, name=f"Transmuted {choice.name} · {element}", mod=score)


def variants(actor, choices, grid=None):
    """Score element changes against the suggested targets without spending resources."""
    if not f.level(actor, "evoker"):
        return []
    results = []
    hot = "Hot Streak" in actor.sheet_traits.get("feats", ())
    for choice in choices:
        versions = list(_variants(actor, choice))
        if not versions and (choice.name not in actor.spells or choice.type != "Sdmg"):
            continue
        targets = [] if grid is None else [grid.arrayCenters.get(c) for c in choice.targets]
        targets = [t for t in targets if t and t not in f.allies(actor, grid)]

        def weight(kind, targets=targets):
            if not targets:
                return 1
            total = 0
            for t in targets:
                traits = getattr(t, "sheet_traits", {})
                if kind not in traits.get("immunities", ()):
                    total += (
                        1.15
                        if kind == "Fire" and hot
                        else 0.5
                        if kind in traits.get("resistances", ())
                        else 1
                    )
            return total / len(targets)

        element = actor.spells[choice.name].get("effect")
        baseline = weight(element)
        original = choice.mod
        if choice.name == "Thunderclap" and grid:
            # Unlike Arcane Pulse the emanation also harms nearby allies.
            original = max(
                0,
                original
                - 7 * sum(t is not actor and f.nearby(actor, t, grid, 5) for t in f.allies(actor, grid)),
            )
        choice.mod = original * baseline
        for version in versions:
            if version.name.startswith("Quickened "):
                version.mod = choice.mod * 0.96
            else:
                benefit = weight(version.name.rsplit(" · ", 1)[1])
                # Keep the full list available for manual play, but let the AI
                # skip equivalent elements when switching would buy nothing.
                version.mod = original * benefit if benefit > baseline else 0
            results.append(version)
    return results


def cast_variant(actor, grid, choice):
    from engine import combat

    name = base_spell(choice.name)
    original = actor.spells.get(name)
    if (
        not original
        or (original.get("combat") != "y" and name not in _ACTIONS)
        or (choice.type == "feature") != (name in _ACTIONS)
    ):
        return False
    base = replace(
        choice,
        name=name,
        action_type="bonus_action" if original.get("time") == "1 Bonus Action" else "action",
    )
    if not any(
        v.name == choice.name and v.action_type == choice.action_type for v in _variants(actor, base)
    ):
        return False
    quick = choice.name.startswith("Quickened ")
    if not quick:
        actor.spells[name] = dict(original, effect=choice.name.rsplit(" · ", 1)[1])
    try:
        cast = combat.healSpellTurn if choice.type == "heal" else combat.castSpellTurn
        success = (
            _execute_special(actor, grid, base) if choice.type == "feature" else cast(actor, base, grid)
        )
        if not success:
            return False
        if quick or name != "Chromatic Orb":
            f.spend(actor, SP, 2 if quick else 1)
        if quick:
            actor._slot_spent = True
            actor.used_features.add("Quickened")
        return True
    finally:
        actor.spells[name] = original


def _active(entry):
    if not entry:
        return False
    focus = getattr(entry.source, "concentration_spell", None)
    return getattr(focus, "spell_name", "") == entry.name


def _special_target(a, grid, name):
    origin = get_actor_anchor(a, grid)
    if _SPECIAL[name][1] == "self":
        if name == "Arcane Vigor":
            return origin, min(12, a.maxHealth - a.health)
        if name in _CREATE:
            return origin, 3 if not a.spellSlots.get(str(_CREATE[name])) else 0
        return origin, 0
    if name in ("Fly", "Jump", "Dragon's Breath"):
        return origin, 0
    candidates = [
        t
        for t in f.units(grid)
        if t not in f.allies(a, grid)
        and t.health > 0
        and legal_target(a, grid, name, get_actor_anchor(t, grid))
    ]
    if candidates:
        return get_actor_anchor(min(candidates, key=lambda t: t.health), grid), {
            _EXHALE: 10,
            _RAM: 6,
            "Gust of Wind": 2,
        }.get(name, 0)
    if name == _RAM:
        return a.concentration_spell.center, 0
    return None, 0


def _sphere(caster, t, focus, grid):
    from engine.combat import takeDmg

    amount = sum(rollDice(focus.tier, 6, grid))
    if not rollSave(t, "Dexterity", focus.dc, grid):
        amount //= 2
    if takeDmg(caster, t, amount, grid, focus.kind) and focus.kind == "Fire":
        f.on_cast(caster, grid, "Flaming Sphere", focus.tier, [t])


def _wind(caster, t, focus, grid):
    from engine.size_utils import can_place_footprint

    start = get_actor_anchor(caster, grid)
    dest = get_actor_anchor(t, grid)
    if not _in_range(grid, start, dest, 60) or not _visible(grid, start, dest):
        return
    x, y = dest[0] - start[0], dest[1] - start[1]
    dx, dy = focus.axis
    if 3 * x * dx + y * dy <= 0 or 3 * (x * dy - y * dx) ** 2 > 4 * (3 * dx * dx + dy * dy):
        return
    if not rollSave(t, "Strength", focus.dc, grid):
        return
    sx, sy = max(
        ((0, 2), (0, -2), (1, 1), (1, -1), (-1, 1), (-1, -1)), key=lambda c: 3 * c[0] * dx + c[1] * dy
    )
    for _ in range(3):
        p = dest[0] + sx, dest[1] + sy
        if (
            p not in grid._coord_idx
            or not can_place_footprint(p, get_size_cat(t), grid, t)
            or any(c in grid.walls for c in compute_footprint(p, get_size_cat(t), grid))
        ):
            break
        dest = p
    grid.moveActor(t, dest, budget_hexes=3, movement="forced")


def _exhale(a, grid, aim):
    from engine.combat import takeDmg

    breath = f.effect(a, "Dragon's Breath")
    caster = breath.source
    focus = caster.concentration_spell
    start = get_actor_anchor(a, grid)
    dx, dy = aim[0] - start[0], aim[1] - start[1]
    amount = sum(rollDice(1 + focus.tier, 6, grid))
    hit = []
    for t in f.units(grid):
        if t is a or not t.alive or not f.nearby(a, t, grid, 15):
            continue
        point = get_actor_anchor(t, grid)
        x, y = point[0] - start[0], point[1] - start[1]
        if 2 * (3**0.5) * abs(dx * y - dy * x) > 3 * dx * x + dy * y or not _visible(grid, start, point):
            continue
        failed = rollSave(t, "Dexterity", focus.dc, grid)
        if takeDmg(caster, t, amount if failed else amount // 2, grid, "Fire"):
            hit.append(t)
    if "Hot Streak" in caster.sheet_traits.get("feats", ()):
        for t in hit:
            old = f.effect(t, "Burning")
            f.apply(t, "Burning", caster, 1, "extinguish", old.value + 1 if old else 1)


def _execute_special(a, grid, choice):
    from engine.combat import _interrupted, takeHealing
    from model.warcraft_spells import _concentrate

    name = choice.name
    if (
        len(choice.targets) != 1
        or not legal_target(a, grid, name, choice.targets[0])
        or not any(n == name and cost == choice.action_type for n, cost, _ in options(a, grid))
    ):
        return False
    point = choice.targets[0]
    target = grid.arrayCenters[point]
    origin = get_actor_anchor(a, grid)
    if name in _CREATE:
        level = _CREATE[name]
        if not f.spend(a, SP, CREATION[level][1]):
            return False
        a.spellSlots[str(level)] += 1
        a.created_slots = getattr(a, "created_slots", {})
        a.created_slots[str(level)] = a.created_slots.get(str(level), 0) + 1
        return True
    if name == _EXHALE:
        _exhale(a, grid, point)
        return True
    if name == _RAM:
        focus = a.concentration_spell
        focus.center = point
        if target:
            _sphere(a, target, focus, grid)
        return True
    if name == _GUST:
        a.concentration_spell.axis = point[0] - origin[0], point[1] - origin[1]
        return True
    spell = a.spells[name]
    free = f.spend(a, name) if a.resources.get(name) else False
    tier = spell["lvl"] if free else _slot(a, name)
    if not free:
        a.spellSlots[str(tier)] -= 1
        a._slot_spent = True
        if _interrupted(a, grid, name, dict(spell, lvl=tier)):
            return True
    if name == "Arcane Vigor":
        bonus = f.stat(a, "Charisma")
        count = min(tier, a.resources["Evoker Hit Dice"], max(1, (a.maxHealth - a.health - bonus + 3) // 4))
        f.spend(a, "Evoker Hit Dice", count)
        takeHealing(a, a, sum(rollDice(count, 6, grid)) + bonus, grid, spell=True)
    elif name == "Jump":
        f.apply(target, name, a, 10, expiry="start")
        if target is a:
            a.speed += 20
    else:
        rounds = 100 if name in ("Detect Magic", "Fly") else 10
        _concentrate(a, grid, name, rounds)
        focus = a.concentration_spell
        focus.tier = tier
        focus.dc = spell["dc"] + int(
            spell.get("source") == "Sorcerer" and bool(f.effect(a, "Innate Sorcery"))
        )
        if name == "Gust of Wind":
            focus.axis = point[0] - origin[0], point[1] - origin[1]
            for other in f.units(grid):
                if other is not a:
                    _wind(a, other, focus, grid)
        else:
            focus.target = target
            f.apply(target, name, a, rounds, expiry="start")
            if name == "Fly" and target is a:
                a.speed += max(0, 60 - a.maxSpeed)
    return True


def _orb(actor, grid, spell, targets):
    from engine import combat

    if not targets:
        return
    tier = spell["lvl"]
    target = targets[0]
    hit = []
    for _ in range(tier + 1):
        natural = combat.attack_roll(
            actor,
            grid,
            advantage=bool(f.effect(actor, "Innate Sorcery") or f.effect(target, "Shining Smite")),
        )
        bonus = spell["attack_mod"] + (sum(rollDice(1, 4, grid)) if f.effect(actor, "Bless") else 0)
        if not combat._attack_hits(target, natural, bonus, grid):
            break
        crit = natural == 20 and combat._can_crit(target)
        rolls = rollDice((tier + 2) * (2 if crit else 1), 8, grid)
        if combat.takeDmg(actor, target, sum(rolls), grid, spell["effect"], attack=True):
            f.on_cast(actor, grid, "Chromatic Orb", tier, [target])
        hit.append(target)
        if len(set(rolls)) == len(rolls):
            break
        target = next(
            (
                t
                for t in f.units(grid)
                if t not in hit
                and t not in f.allies(actor, grid)
                and t.alive
                and t.health > 0
                and f.nearby(hit[-1], t, grid, 30)
                and _visible(grid, get_actor_anchor(actor, grid), get_actor_anchor(t, grid))
            ),
            None,
        )
        if target is None:
            break


def resolve_special(actor, grid, choice, spell, targets):
    from engine.combat import takeDmg
    from model.warcraft_spells import _concentrate

    if not f.level(actor, "evoker"):
        return False
    name = choice.name
    if name == "Chromatic Orb":
        _orb(actor, grid, spell, targets)
    elif name == "Arcane Pulse" or (name == "Thunderclap" and spell["effect"] != "Thunder"):
        radius = 10 if name == "Arcane Pulse" else 5
        dice = 1 if radius == 10 else 1 + sum(actor.lvl >= n for n in (5, 11, 17))
        damage = sum(rollDice(dice, 8 if radius == 10 else 6, grid))
        hit = []
        for target in f.units(grid):
            if (
                target is actor
                or not target.alive
                or not f.nearby(actor, target, grid, radius)
                or radius == 10
                and target in f.allies(actor, grid)
            ):
                continue
            if rollSave(target, "Constitution", spell["dc"], grid):
                if takeDmg(actor, target, damage, grid, spell["effect"]):
                    hit.append(target)
                if radius == 10:
                    f.apply(target, name, actor, 2)
        f.on_cast(actor, grid, name, 0, hit)
    elif name == "Flaming Sphere":
        cells = list(getattr(choice, "area_coords", None) or choice.targets)
        area = getattr(choice, "area_coords", None)
        center = (
            min(area, key=lambda p: sum(grid.doubledHeight(p, c) for c in area))
            if area
            else getattr(choice, "castCoord", None) or cells[0]
        )
        if center not in grid._coord_idx:
            return False
        # Prefer an unoccupied hex near the selected center.
        possible = [center] + [grid._coord_list[i] for i in grid.neighbors(center)]
        point = next(
            (
                p
                for p in possible
                if not grid.arrayCenters[p]
                and p not in grid.walls
                and _in_range(grid, get_actor_anchor(actor, grid), p, 60)
            ),
            None,
        )
        if point is None:
            return True
        _concentrate(actor, grid, name, 10)
        focus = actor.concentration_spell
        focus.center, focus.tier, focus.dc, focus.kind = point, spell["lvl"], spell["dc"], spell["effect"]
    else:
        return False
    return True


def target_rule(name):
    name = base_spell(name)
    return _RULES.get(name) or _SPECIAL.get(name)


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
    breath = f.effect(a, "Dragon's Breath")
    if breath and _active(breath) and breath.source.concentration_spell.target is a:
        yield _EXHALE, "action", 10
    if not f.level(a, "evoker"):
        return
    for name, tier in _CREATE.items():
        level, cost = CREATION[tier]
        if f.level(a, "evoker") >= level and a.resources.get(SP, 0) >= cost:
            yield name, "bonus_action", 0
    current = getattr(getattr(a, "concentration_spell", None), "spell_name", "")
    if current == "Flaming Sphere":
        yield _RAM, "bonus_action", 7
    elif current == "Gust of Wind":
        yield _GUST, "bonus_action", 0
    for name in ("Arcane Vigor", "Detect Magic", "Gust of Wind", "Jump", "Fly", "Dragon's Breath"):
        if name not in a.spells or getattr(a, "active_form", None) or f.effect(a, "Rage"):
            continue
        if name == "Arcane Vigor" and (not a.resources.get("Evoker Hit Dice") or a.health >= a.maxHealth):
            continue
        if _slot(a, name) or (a.resources.get(name) and "Quickened" not in a.used_features):
            yield name, "action" if name in _ACTIONS else "bonus_action", 0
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
    name = base_spell(name)
    origin = get_actor_anchor(actor, grid)
    if name == _RAM:
        focus = getattr(actor, "concentration_spell", None)
        return (
            getattr(focus, "spell_name", "") == "Flaming Sphere"
            and _in_range(grid, focus.center, coord, 30)
            and coord not in grid.walls
            and _visible(grid, focus.center, coord)
        )
    if not _in_range(grid, origin, coord, target_rule(name)[0]) or not _visible(grid, origin, coord):
        return False
    target = grid.arrayCenters[coord]
    if name in _SPECIAL:
        if _SPECIAL[name][1] == "self":
            return target is actor
        return bool(
            target and target.alive and (target in f.allies(actor, grid)) == (_SPECIAL[name][1] == "ally")
        )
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
    if name in _SPECIAL:
        return _special_target(actor, grid, name)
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
    if name in _SPECIAL:
        return _execute_special(a, grid, choice)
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
    if f.effect(a, "Arcane Pulse"):
        a.speed = max(0, a.speed - 10)
    if f.effect(a, "Jump"):
        a.speed += 20
    if _active(f.effect(a, "Fly")):
        a.speed = max(a.speed, 60)
    for entry in list(getattr(a, "effects", ())):
        if entry.name in ("Dragon's Breath", "Fly", "Detect Magic") and (
            not _active(entry) or entry.source.concentration_spell.target is not a
        ):
            a.effects.remove(entry)
        if entry.name == SCALES and not _scales(a):
            a.effects.remove(entry)


def end(a, grid):
    from engine.combat import takeHealing
    from engine.forms import revert

    focus = getattr(a, "concentration_spell", None)
    for caster in f.units(grid) if hasattr(grid, "party") else ():
        ongoing = getattr(caster, "concentration_spell", None)
        if not a.alive:
            break
        if getattr(ongoing, "spell_name", "") == "Flaming Sphere" and _in_range(
            grid, ongoing.center, get_actor_anchor(a, grid), 5
        ):
            _sphere(caster, a, ongoing, grid)
        if getattr(ongoing, "spell_name", "") == "Gust of Wind" and a is not caster:
            _wind(caster, a, ongoing, grid)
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
