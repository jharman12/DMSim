"""State owned by actors, so turns, undo and trial copies share identical rules."""

from dataclasses import dataclass
from engine.dice import rollDice, rollSave
from engine.size_utils import actor_to_actor_distance, get_actor_anchor
from engine.utils import safe_log
from engine import forms, hero_classes, traps, evoker
from model import warcraft_spells


@dataclass
class Effect:
    name: str
    source: object
    remaining: int
    expiry: str = "end"
    value: int = 0


def effect(target, name, source=None):
    return next(
        (
            e
            for e in getattr(target, "effects", ())
            if e.name == name and (source is None or e.source is source)
        ),
        None,
    )


def apply(target, name, source, turns, expiry="end", value=0):
    if not hasattr(target, "effects"):
        target.effects = []
    old = effect(target, name, source)
    if old:
        target.effects.remove(old)
    target.effects.append(Effect(name, source, turns, expiry, value))


def units(grid):
    return list(getattr(grid, "party", [])) + list(getattr(grid, "enemy", []))


def allies(actor, grid):
    return grid.party if actor in grid.party else grid.enemy


def nearby(a, b, grid, feet):
    return a is b or actor_to_actor_distance(a, b, grid) * 5 <= feet


def stat(a, ability):
    return (int(a.modDict[ability]) - 10) // 2


def level(a, prefix):
    return next(
        (v for k, v in getattr(a, "builds", {}).items() if k == prefix or k.startswith(prefix + ".")), 0
    )


def slot_for(a, spell):
    tier = int(spell["lvl"])
    if not tier:
        return "0"
    if (
        spell.get("source") == "Warlock"
        and getattr(a, "pact_level", 0) >= tier
        and getattr(a, "resources", {}).get("Pact Magic")
    ):
        return "Pact Magic"
    return str(tier) if a.spellSlots.get(str(tier)) else None


def reset(a):
    warlock = getattr(a, "classes", {}).get("Warlock", 0) if getattr(a, "separate_pact", False) else 0
    if not getattr(a, "builds", None) and not warlock:
        return
    forms.restore_sheet(a)
    warcraft_spells.reset_spells(a)
    a.strategy = getattr(a, "strategy", "Balanced")
    a.role = getattr(a, "role", "Balanced")
    a.sheet_traits = getattr(a, "sheet_traits", {})
    end_vampiric(a)
    if effect(a, "Aid"):
        a.maxHealth -= 5
        a.health = min(a.health, a.maxHealth)
    a.effects = []
    a.resource_max = {}
    a.used_features = set()
    a.temp_hp = 0
    a.temp_source = ""
    a.creature_type = "Humanoid"
    cha, wis = stat(a, "Charisma"), stat(a, "Wisdom")
    pools = a.resource_max
    if warlock:
        a.pact_level = min(5, (warlock + 1) // 2)
        pools["Pact Magic"] = 1 + sum(warlock >= x for x in (2, 11, 17))
    fighter = max(level(a, "warrior.arms"), level(a, "warrior.protection"))
    if fighter >= 3:
        pools["Superiority Dice"] = 4 + int(fighter >= 7) + int(fighter >= 15)
    dk = level(a, "death_knight")
    if dk:
        a.creature_type = "Undead"
        pools["Death Coil"] = max(1, 1 + cha)
        if dk >= 2:
            pools["Rune Strike"] = 1
        if dk >= 3:
            pools["Runic Power"] = 2 + int(dk >= 11)
        melee = [w.name for w in a.weaponList if w.attackType == "Melee" and w.name != "Unarmed Strike"]
        selected = a.sheet_traits.get("rune_weapon") or next(iter(melee), None)
        a.rune_weapon = selected if selected in melee and dk >= 3 else None
        if a.rune_weapon and level(a, "death_knight.blood"):
            temporary(a, dk + cha, "Blood")
    if level(a, "evoker"):
        pools["Innate Sorcery"] = 2
        if level(a, "evoker") >= 2:
            pools["Sorcery Points"] = level(a, "evoker")
    if level(a, "hunter") or level(a, "demon_hunter"):
        n = max(level(a, "hunter"), level(a, "demon_hunter"))
        pools["Hunter's Mark"] = 2 + sum(n >= x for x in (5, 9, 13, 17))
    if (n := level(a, "demon_hunter")) >= 3:
        pools["Soul Fragments"] = max(1, wis) + int(n >= 13) + int(n >= 17)
    if (n := level(a, "priest")) >= 2:
        pools["Channel Divinity"] = 2 + int(n >= 6) + int(n >= 18)
        if level(a, "priest.shadow") >= 3:
            pools["Devouring Plague"] = max(1, wis)
            if n >= 6:
                pools["Dispersion"] = 1
    if level(a, "paladin"):
        pools["Lay on Hands"] = 5 * level(a, "paladin")
        if level(a, "paladin") >= 3:
            pools["Channel Divinity"] = 2 + int(level(a, "paladin") >= 11)
    if n := level(a, "shaman"):
        pools["Rage"] = 2 + sum(n >= x for x in (3, 6, 12, 17))
    if level(a, "monk") >= 2:
        pools["Focus"] = level(a, "monk")
    if level(a, "druid") >= 2:
        pools["Wild Shape"] = 2 + int(level(a, "druid") >= 6) + int(level(a, "druid") >= 17)
    hero_classes.reset(a)
    a.resources = dict(pools)
    for key, remaining in getattr(a, "starting_resources", {}).items():
        if key in pools:
            a.resources[key] = min(pools[key], max(0, int(remaining)))


def temporary(target, amount, source):
    if amount >= getattr(target, "temp_hp", 0):
        target.temp_hp, target.temp_source = amount, source


def spend(a, key, amount=1):
    if amount < 1 or getattr(a, "resources", {}).get(key, 0) < amount:
        return False
    a.resources[key] -= amount
    return True


def rest(a, long=False):
    for key, maximum in a.resource_max.items():
        if long or key in ("Focus", "Superiority Dice", "Pact Magic", "Dispersion"):
            a.resources[key] = maximum
        elif key in ("Channel Divinity", "Runic Power", "Rage", "Wild Shape"):
            a.resources[key] = min(maximum, a.resources[key] + 1)
    if long:
        a.spellSlots = a.maxSpellSlots.copy()
        if level(a, "death_knight.blood") and a.rune_weapon:
            temporary(a, level(a, "death_knight") + stat(a, "Charisma"), "Blood")


def tick(a, grid, timing):
    for target in units(grid):
        for entry in list(getattr(target, "effects", ())):
            if entry.source is a and entry.expiry == timing:
                entry.remaining -= 1
                if entry.remaining <= 0:
                    target.effects.remove(entry)


def begin(actor, grid):
    tick(actor, grid, "start")
    warcraft_spells.turn_start(actor, grid)
    burning = effect(actor, "Burning")
    if burning:
        from engine.combat import takeDmg

        takeDmg(burning.source, actor, sum(rollDice(burning.value, 4, grid)), grid, "Fire")
    if effect(actor, "Chains of Ice"):
        actor.speed //= 2
    if effect(actor, "Frostscythe") or effect(actor, "Azure Strike"):
        actor.speed = max(0, actor.speed - 10)
    if effect(actor, "Remorseless Winter"):
        actor.speed = 10
    if hasattr(actor, "used_features"):
        actor.used_features.clear()
    forms.begin(actor, grid)
    traps.begin(actor, grid)
    evoker.begin(actor, grid)
    if effect(actor, "Dispersion"):
        actor.speed = 40
        actor.reaction = 0
        actor.hasAction = actor.hasBonusAction = False


def end(actor, grid):
    traps.end(actor, grid)
    evoker.end(actor, grid)
    warcraft_spells.turn_end(actor, grid)
    tick(actor, grid, "end")
    forms.end(actor, grid)
    vampiric = effect(actor, "Vampiric Blood")
    if vampiric:
        vampiric.remaining -= 1
        if vampiric.remaining <= 0:
            from engine.persistent import end_concentration

            end_concentration(actor, grid)
    for entry in list(getattr(actor, "effects", ())):
        if (
            entry.name == "Poisoned"
            and entry.value
            and not rollSave(actor, "Constitution", entry.value, grid)
        ):
            actor.effects.remove(entry)
            continue
        if entry.expiry == "target_end":
            entry.remaining -= 1
            if entry.remaining <= 0:
                actor.effects.remove(entry)


def end_vampiric(actor):
    entry = effect(actor, "Vampiric Blood")
    if entry:
        actor.maxHealth -= entry.value
        actor.health = min(actor.health, actor.maxHealth)
        actor.effects.remove(entry)


def mitigate(a, t, grid, damage_type, amount):
    if damage_type == "Fire" and effect(t, "Combustion"):
        return 0
    traits = getattr(t, "sheet_traits", {})
    if damage_type and damage_type in traits.get("immunities", ()):
        return 0
    ward = getattr(t, "temp_source", "") == "Luminous Barrier" and getattr(t, "temp_hp", 0) > 0
    amount = forms.mitigate(a, t, grid, damage_type, amount)
    resist = damage_type in traits.get("resistances", ()) or forms.resistant(t, damage_type, grid)
    resist |= bool(
        effect(t, "Apotheosis") and damage_type in ("Bludgeoning", "Piercing", "Radiant", "Slashing")
    )
    resist |= bool(effect(a, "Fiery Brand", t))
    resist |= bool(effect(t, "Warding Maneuver") or effect(t, "Dispersion"))
    feats = getattr(a, "sheet_traits", {}).get("feats", ())
    if (
        (
            damage_type == "Cold"
            and ("Fingers of Frost" in feats or (level(a, "death_knight.frost") and a.rune_weapon))
        )
        or (damage_type == "Necrotic" and level(a, "death_knight.unholy") and a.rune_weapon)
        or (damage_type == "Fire" and "Hot Streak" in feats)
    ):
        resist = False
    if damage_type in ("Cold", "Psychic", "Necrotic") and hasattr(grid, "party"):
        resist |= any(
            level(x, "death_knight") >= 7
            and x.health > 0
            and nearby(x, t, grid, 30 if level(x, "death_knight") >= 18 else 10)
            for x in allies(t, grid)
        )
    if ward or resist:
        return amount // 2
    return amount


def superiority(a):
    n = level(a, "warrior")
    return 12 if n >= 18 else 10 if n >= 10 else 8


def trained(a, name):
    return name in getattr(a, "sheet_traits", {}).get("feats", ())


def reaction_allowed(a, grid, trigger):
    mode = getattr(a, "reaction_mode", "Automatic")
    if not a.reaction or mode == "Never" or a.health <= 0 or getattr(a, "cc", []):
        return False
    ask = getattr(getattr(grid, "graphicsViewer", None), "ask_reaction", None)
    return mode != "Ask" or not ask or ask(a, trigger)


def warding(target, grid, total):
    if not hasattr(grid, "party"):
        return False
    for protector in allies(target, grid):
        if (
            trained(protector, "Warding Maneuver")
            and protector.reaction
            and protector.health > 0
            and any(w.attackType == "Melee" for w in protector.weaponList)
            and nearby(protector, target, grid, 5)
            and getattr(protector, "resources", {}).get("Superiority Dice")
            and reaction_allowed(protector, grid, "Warding Maneuver")
            and spend(protector, "Superiority Dice")
        ):
            protector.reaction = 0
            if total < target.ac + sum(rollDice(1, superiority(protector), grid)):
                return True
            apply(target, "Warding Maneuver", protector, 1, "hit")
            break
    return False


def melee_adjust(actor, target, grid):
    extra = 0
    for entry in list(getattr(actor, "effects", ())):
        if entry.name == "Battle Shout":
            extra += sum(rollDice(1, entry.value, grid))
        elif entry.name == "Demoralizing Shout" and target is not entry.source:
            extra -= sum(rollDice(1, entry.value, grid))
        else:
            continue
        actor.effects.remove(entry)
    return extra


def on_strike(actor, target, weapon, grid, critical, reaction):
    bonus = forms.on_strike(actor, target, weapon, grid, critical, reaction)
    bonus.extend(traps.on_strike(actor, target, weapon, grid, critical, reaction))
    bonus.extend(evoker.on_strike(actor, target, weapon, grid, critical, reaction))
    bonus.extend(warcraft_spells.on_hit(actor, target, weapon, grid, critical))
    if effect(actor, "Ebon Might"):
        bonus.append((sum(rollDice(2 if critical else 1, 4, grid)), "Force"))
    if not getattr(actor, "builds", {}):
        return bonus
    multiplier = 2 if critical else 1
    if (
        trained(actor, "Mortal Strike")
        and not effect(target, "Mortal Strike")
        and spend(actor, "Superiority Dice")
    ):
        bonus.append(
            (sum(rollDice(multiplier, superiority(actor), grid)), getattr(weapon, "damage_type", ""))
        )
        apply(target, "Mortal Strike", actor, 2)
    melee = weapon.attackType == "Melee"
    dk = level(actor, "death_knight")
    if dk and melee:
        if dk >= 11:
            bonus.append((sum(rollDice(multiplier, 8, grid)), "Necrotic"))
        if (
            weapon.name == actor.rune_weapon
            and level(actor, "death_knight.unholy")
            and "Unholy" not in actor.used_features
            and any(
                x in weapon.name.lower()
                for x in ("greatsword", "greataxe", "maul", "halber", "lance", "glaive", "pike")
            )
        ):
            actor.used_features.add("Unholy")
            bonus.append((max(1, stat(actor, "Charisma")), "Necrotic"))
        if getattr(actor, "strike_option", None) == "Leeching Strike" and actor.hasBonusAction:
            from engine.combat import takeHealing

            actor.spellSlots["3"] -= 1
            actor._slot_spent = True
            actor.hasBonusAction = False
            bonus.append((sum(rollDice(3 * multiplier, 8, grid)), "Necrotic"))
            takeHealing(actor, actor, sum(rollDice(3, 4, grid)), grid, spell=True)
        elif getattr(actor, "strike_option", None) == "Scourge Strike" and actor.hasBonusAction:
            actor.spellSlots["1"] -= 1
            actor._slot_spent = True
            actor.hasBonusAction = False
            bonus.append((sum(rollDice(2 * multiplier, 6, grid)), "Necrotic"))
            dc = 8 + stat(actor, "Charisma") + actor.proficiency
            if rollSave(target, "Constitution", dc, grid):
                apply(target, "Poisoned", actor, 10, "target_end", dc)
        elif dk >= 2 and not reaction and actor.hasBonusAction and actor.strategy != "Conservative":
            slot = 1 if spend(actor, "Rune Strike") else 0
            if not slot and not getattr(actor, "_slot_spent", False):
                available = [int(k) for k, n in actor.spellSlots.items() if k != "0" and n]
                if available:
                    slot = (max if actor.strategy in ("Aggressive", "All-in") else min)(available)
                    actor.spellSlots[str(slot)] -= 1
                    actor._slot_spent = True
            if slot:
                actor.hasBonusAction = False
                n = slot + 1 + int(getattr(target, "creature_type", "") == "Celestial")
                amount = sum(rollDice(n * multiplier, 8, grid))
                bonus.append((amount, "Necrotic"))
                safe_log(f"{actor.name} uses Rune Strike ({amount} Necrotic).", grid)
                if actor.rune_weapon and actor.resources.get("Runic Power"):
                    rune = hero_classes.runic_power(actor, target, grid)
                    if rune == "blood" and actor.health < actor.maxHealth:
                        spend(actor, "Runic Power")
                        actor.pending_blood = amount
                    elif rune == "unholy":
                        spend(actor, "Runic Power")
                        apply(target, "Unholy curse", actor, 2)
                    elif rune == "frost":
                        from engine.combat import takeDmg

                        spend(actor, "Runic Power")
                        frost = sum(rollDice(2, 6, grid))
                        bonus.append((frost, "Cold"))
                        for other in units(grid):
                            if (
                                other is not target
                                and other not in allies(actor, grid)
                                and nearby(target, other, grid, 10)
                            ):
                                takeDmg(actor, other, frost, grid, "Cold")
    if effect(target, "Death and Decay", actor):
        bonus.append((sum(rollDice(multiplier, 6, grid)), "Necrotic"))
    if effect(target, "Hunter's Mark", actor):
        bonus.append((sum(rollDice(multiplier, 6, grid)), "Force"))
        bonus.extend(hero_classes.torment(actor, target, grid))
    return bonus


def on_damage(actor, target, grid, damage_type, amount, defeated):
    from engine.combat import takeHealing

    if 0 < target.health <= target.maxHealth // 2 and reaction_spell(target, grid, "Guided Prayer"):
        takeHealing(target, target, sum(rollDice(8, 4, grid)) + stat(target, "Charisma"), grid, spell=True)
        apply(target, "Guided Prayer", target, 2 if getattr(target, "_taking_turn", False) else 1)
    warcraft_spells.after_damage(actor, target, grid)
    traps.on_damage(target)
    ward = effect(target, "Warding Maneuver")
    if ward:
        target.effects.remove(ward)
    if damage_type == "Necrotic" and getattr(actor, "pending_blood", 0):
        healing = min(amount, actor.pending_blood)
        actor.pending_blood = 0
        if healing:
            takeHealing(actor, actor, healing, grid)
    if not defeated or not hasattr(grid, "party") or target in allies(actor, grid):
        return
    if level(actor, "death_knight.blood") >= 3 and actor.rune_weapon:
        temporary(actor, level(actor, "death_knight") + stat(actor, "Charisma"), "Blood")
    for ally in allies(actor, grid):
        if (
            level(ally, "demon_hunter") >= 3
            and ally.reaction
            and ally.health > 0
            and ally.resources["Soul Fragments"] < ally.resource_max["Soul Fragments"]
            and nearby(ally, target, grid, 30)
            and reaction_allowed(ally, grid, "Soul Fragment recovery")
        ):
            ally.reaction = 0
            ally.resources["Soul Fragments"] += 1


def reaction_spell(actor, grid, name):
    if not getattr(actor, "builds", None) or name not in actor.spells:
        return False
    slot = slot_for(actor, actor.spells[name])
    if not slot or getattr(actor, "_slot_spent", False) or not reaction_allowed(actor, grid, name):
        return False
    actor.spellSlots[slot] -= 1
    actor.reaction = 0
    if getattr(actor, "_taking_turn", False):
        actor._slot_spent = True
    safe_log(f"{actor.name} casts {name}.", grid)
    return True


def on_heal(actor, target, grid, actual, spell=False):
    forms.on_heal(actor, target, grid, actual, spell)
    if actual and spell and level(actor, "priest.discipline") >= 3:
        apply(target, "Atonement", actor, 2)
    if actual and spell and level(actor, "paladin.holy") >= 3:
        from engine.combat import takeHealing

        for ally in allies(actor, grid):
            if ally is not target and effect(ally, "Beacon of Light", actor) and actual >= 2:
                takeHealing(actor, ally, actual // 2, grid)


def on_failed_save(target, grid):
    """An automatic decision uses Devouring Plague only on hostile creatures."""
    if not getattr(grid, "party", None) or target.health <= 0:
        return
    from engine.combat import takeDmg, takeHealing

    for priest in list(grid.enemy if target in grid.party else grid.party):
        if (
            level(priest, "priest.shadow") >= 3
            and priest.health > 0
            and target.health > 0
            and not getattr(priest, "using_plague", False)
            and nearby(priest, target, grid, 30)
            and spend(priest, "Devouring Plague")
        ):
            priest.using_plague = True
            try:
                damage = takeDmg(priest, target, sum(rollDice(1, 10, grid)), grid, "Necrotic")
                takeHealing(priest, priest, damage, grid)
            finally:
                priest.using_plague = False


def on_cast(actor, grid, spell_name, slot_level, damaged_targets):
    from engine.combat import takeHealing

    if damaged_targets and actor.is_player and actor.spells.get(spell_name, {}).get("effect") == "Radiant":
        shadow = effect(actor, "Shadowform")
        if shadow:
            actor.effects.remove(shadow)
    if "Hot Streak" in getattr(actor, "sheet_traits", {}).get("feats", ()):
        if actor.spells.get(spell_name, {}).get("effect") == "Fire":
            for target in damaged_targets:
                old = effect(target, "Burning")
                apply(target, "Burning", actor, 1, "extinguish", old.value + 1 if old else 1)
    if damaged_targets and slot_level and level(actor, "priest.discipline") >= 3:
        for target in units(grid):
            if effect(target, "Atonement", actor):
                takeHealing(actor, target, int(slot_level), grid)


def target_rule(name):
    if evoker.target_rule(name):
        return evoker.target_rule(name)
    if traps.target_rule(name):
        return traps.target_rule(name)
    if hero_classes.target_rule(name):
        return hero_classes.target_rule(name)
    if name in ("Misty Step", "Infernal Strike", "Heroic Leap"):
        return 30, "point"
    if name in ("Command Beast", "Attack with Beast", "Command Familiar"):
        from engine import companions

        return companions.target_rule(name)
    rule = forms.target_rule(name)
    if rule:
        return rule
    if name.startswith(("Scourge Strike", "Leeching Strike")):
        return (10 if name.endswith("reach") else 5), "enemy"
    if name == "Quickened Fire Bolt":
        return 120, "enemy"
    if name.startswith("Death Coil"):
        return 60, "ally" if "heal" in name else "enemy"
    return {
        "Hunter's Mark": (90, "enemy"),
        "Holy Bolt": (60, "enemy"),
        "Beacon of Light": (60, "ally"),
        "Lay on Hands": (5, "ally"),
        "Soul Cleave": (0, "self"),
    }.get(name, (0, "self"))


def legal_target(actor, grid, name, coord):
    if evoker.target_rule(name):
        return evoker.legal_target(actor, grid, name, coord)
    if name == "Attack Totem":
        return forms.legal_totem(actor, grid, coord)
    if name in ("Command Beast", "Attack with Beast", "Command Familiar"):
        from engine import companions

        return companions.legal_target(actor, grid, name, coord)
    feet, side = target_rule(name)
    if side == "point":
        anchor = get_actor_anchor(actor, grid)
        if name == "Heroic Leap":
            feet = actor.modDict["Strength"]
        if name in ("Misty Step", "Heroic Leap", "Infernal Strike"):
            from engine.size_utils import can_place_footprint, compute_footprint, get_size_cat

            if coord not in grid._coord_idx or not can_place_footprint(
                coord, get_size_cat(actor), grid, actor
            ):
                return False
            if any(c in grid.walls for c in compute_footprint(coord, get_size_cat(actor), grid)):
                return False
            if name == "Misty Step" and coord != anchor and grid.walls:
                from engine.targeting import drawLine

                if any(c in grid.walls for c in drawLine(anchor, coord, grid)):
                    return False
        return (
            grid.arrayCenters.get(coord) == ""
            and coord not in getattr(grid, "walls", ())
            and grid.distanceCalc(grid._coord_idx[anchor], grid._coord_idx[coord]) * 5 <= feet
            and not any(getattr(u, "totem", None) and u.totem.coord == coord for u in units(grid))
        )
    target = grid.arrayCenters.get(coord)
    if not target or not target.alive:
        return False
    if name == traps.STING and not traps.can_sting(actor, target, grid):
        return False
    if side == "self":
        return target is actor
    if (side == "ally") != (target in allies(actor, grid)):
        return False
    if name == "Beacon of Light" and target is actor:
        return False
    if (
        name.startswith("Death Coil")
        and "heal" in name
        and getattr(target, "creature_type", "") != "Undead"
    ):
        return False
    if not nearby(actor, target, grid, feet):
        return False
    if actor is not target and getattr(grid, "walls", None):
        from engine.targeting import drawLine

        if any(c in grid.walls for c in drawLine(get_actor_anchor(actor, grid), coord, grid)):
            return False
    return True


def options(a, grid):
    """Name, action cost, expected value before target-specific adjustments."""
    if effect(a, "Burning"):
        yield "Extinguish", "action", effect(a, "Burning").value * 2
    if not getattr(a, "builds", {}):
        return
    pools = a.resources
    yield from forms.options(a, grid)
    yield from hero_classes.options(a, grid)
    yield from traps.options(a, grid)
    yield from evoker.options(a, grid)
    if (
        "Misty Step" in a.spells
        and a.spellSlots.get("2", 0)
        and not getattr(a, "_slot_spent", False)
        and not getattr(a, "active_form", None)
        and not effect(a, "Rage")
    ):
        yield "Misty Step", "bonus_action", 0
    if pools.get("Superiority Dice"):
        for option in ("Battle Shout", "Demoralizing Shout", "Heroic Leap"):
            if trained(a, option):
                yield option, "bonus_action", 8
    if not getattr(a, "_slot_spent", False) and a.spellSlots.get("1", 0):
        if "Infernal Strike" in a.spells:
            yield "Infernal Strike", "action", 7
        if "Vampiric Blood" in a.spells and not effect(a, "Vampiric Blood"):
            yield "Vampiric Blood", "action", 7 if a.health < a.maxHealth // 2 else 0
        if "Scourge Strike" in a.spells and a.hasBonusAction:
            weapon = next((w for w in a.weaponList if w.attackType == "Melee"), None)
            if weapon:
                yield "Scourge Strike" + (" · reach" if weapon.range >= 10 else ""), "action", 6
    if (
        "Leeching Strike" in a.spells
        and a.hasBonusAction
        and not getattr(a, "_slot_spent", False)
        and a.spellSlots.get("3", 0)
    ):
        weapon = next((w for w in a.weaponList if w.attackType == "Melee"), None)
        if weapon:
            yield (
                "Leeching Strike" + (" · reach" if weapon.range >= 10 else ""),
                "action",
                18 if a.health < a.maxHealth else 5,
            )
    if (
        pools.get("Sorcery Points", 0) >= 2
        and "Quickened Spell" in a.sheet_traits.get("feats", ())
        and "Fire Bolt" in a.spells
        and not getattr(a, "_slot_spent", False)
    ):
        yield "Quickened Fire Bolt", "bonus_action", 10
    if pools.get("Death Coil"):
        limit = min(pools["Death Coil"], max(1, stat(a, "Charisma")))
        for n in range(1, limit + 1):
            yield f"Death Coil {n}d8", "bonus_action", 3.4 * n
            yield f"Death Coil heal {n}d8", "bonus_action", 4.5 * n
    if pools.get("Innate Sorcery") and not effect(a, "Innate Sorcery"):
        yield "Innate Sorcery", "bonus_action", 35
    if pools.get("Hunter's Mark") and not any(
        effect(t, "Hunter's Mark", a) and t.alive for t in units(grid)
    ):
        yield "Hunter's Mark", "bonus_action", 22
    if pools.get("Soul Fragments"):
        yield (
            "Soul Cleave",
            "action",
            (6.5 + stat(a, "Wisdom"))
            * sum(
                (-1 if t in allies(a, grid) else 1)
                for t in units(grid)
                if t is not a and nearby(a, t, grid, 10)
            )
            + 5 * a.twoAttacks,
        )
    if pools.get("Channel Divinity"):
        if level(a, "priest.shadow") >= 3 and not effect(a, "Shadowform"):
            yield "Shadowform", "bonus_action", 20
        if level(a, "priest.discipline") >= 3:
            yield "Holy Bolt", "bonus_action", 14
            if level(a, "priest.discipline") >= 6 and any(effect(t, "Atonement", a) for t in units(grid)):
                yield "Luminous Barrier", "bonus_action", 18
        if level(a, "paladin.holy") >= 3 and not any(effect(t, "Beacon of Light", a) for t in units(grid)):
            yield "Beacon of Light", "action", 9
    if pools.get("Lay on Hands"):
        yield "Lay on Hands", "bonus_action", pools["Lay on Hands"]


def choices(actor, grid):
    from engine.combat import myAction

    result = forms.totem_attacks(actor, grid)
    if not getattr(actor, "builds", {}) and not effect(actor, "Burning"):
        return result
    origin = get_actor_anchor(actor, grid)
    for name, cost, value in options(actor, grid):
        side = target_rule(name)[1]
        if evoker.target_rule(name):
            dest, value = evoker.choose_target(actor, grid, name)
            if dest is not None:
                result.append(myAction(name, "feature", value, 1, origin, origin, [dest], action_type=cost))
            continue
        if side == "point":
            origin_index = grid._coord_idx[origin]
            dest = (
                traps.recommend(actor, grid, name)
                if name in traps.TRAPS
                else min(
                    (c for c in grid.arrayCenters if legal_target(actor, grid, name, c)),
                    key=lambda c: grid.distanceCalc(origin_index, grid._coord_idx[c]),
                    default=None,
                )
            )
            if dest:
                result.append(myAction(name, "feature", value, 1, origin, origin, [dest], action_type=cost))
            continue
        candidates = [actor] if side == "self" else units(grid)
        legal = [t for t in candidates if legal_target(actor, grid, name, get_actor_anchor(t, grid))]
        if not legal:
            continue
        if side == "ally":
            target = max(legal, key=lambda t: t.maxHealth - t.health)
            if name not in ("Beacon of Light", "Innervate"):
                value = min(value, max(0, target.maxHealth - target.health))
                if value and target.health <= 0:
                    value += 100
        else:
            target = min(legal, key=lambda t: t.health)
        result.append(
            myAction(
                name,
                "feature",
                value,
                1,
                origin,
                origin,
                [get_actor_anchor(target, grid)],
                action_type=cost,
            )
        )
    return result


def execute(a, grid, choice):
    from engine.combat import takeDmg, takeHealing, resolve_strike

    name = choice.name
    if name == "Attack Totem":
        return forms.execute(a, grid, choice)
    if not any(n == name and cost == choice.action_type for n, cost, _ in options(a, grid)):
        return False
    if len(choice.targets) != 1 or not legal_target(a, grid, name, choice.targets[0]):
        return False
    target = grid.arrayCenters[choice.targets[0]]
    if forms.target_rule(name):
        return forms.execute(a, grid, choice)
    if hero_classes.target_rule(name):
        return hero_classes.execute(a, grid, choice)
    if traps.target_rule(name):
        return traps.execute(a, grid, choice)
    if evoker.target_rule(name):
        return evoker.execute(a, grid, choice)
    if name in ("Heroic Leap", "Infernal Strike"):
        leap = name == "Heroic Leap"
        if leap:
            spend(a, "Superiority Dice")
        else:
            a.spellSlots["1"] -= 1
            a._slot_spent = True
        grid.moveActor(a, choice.targets[0], movement="teleport")
        damage = sum(rollDice(1, superiority(a), grid) if leap else rollDice(2, 6, grid))
        for other in units(grid):
            if other is a or not nearby(a, other, grid, 5 if leap else 10):
                continue
            dc = (
                8
                + a.proficiency
                + (max(stat(a, "Strength"), stat(a, "Dexterity")) if leap else stat(a, "Wisdom"))
            )
            failed = rollSave(other, "Strength" if leap else "Dexterity", dc, grid)
            takeDmg(a, other, damage if failed else damage // 2, grid, "Bludgeoning" if leap else "Fire")
            if failed and not leap:
                apply(other, name, a, 1, "start")
        return True
    if name == "Misty Step":
        from engine.size_utils import can_place_footprint, get_size_cat

        if not can_place_footprint(choice.targets[0], get_size_cat(a), grid, a):
            return False
        a.spellSlots["2"] -= 1
        a._slot_spent = True
        grid.moveActor(a, choice.targets[0], movement="teleport")
        return True
    if name == "Extinguish":
        a.effects.remove(effect(a, "Burning"))
        return True
    wis, cha = stat(a, "Wisdom"), stat(a, "Charisma")
    if name in ("Battle Shout", "Demoralizing Shout"):
        spend(a, "Superiority Dice")
        battle = name == "Battle Shout"
        for other in units(grid):
            if other is not a and (other in allies(a, grid)) == battle and nearby(a, other, grid, 30):
                apply(other, name, a, 1 if battle else 2, "start" if battle else "end", superiority(a))
    elif name.startswith(("Scourge Strike", "Leeching Strike")):
        from engine.combat import weaponAttack

        weapon = next(w for w in a.weaponList if w.attackType == "Melee")
        a.strike_option = name.split(" ·")[0]
        try:
            weaponAttack(a, [target], weapon, grid)
        finally:
            a.strike_option = None
    elif name == "Vampiric Blood":
        from engine.persistent import end_concentration
        from types import SimpleNamespace

        end_concentration(a, grid)
        a.spellSlots["1"] -= 1
        a._slot_spent = True
        a.maxHealth += 10
        apply(a, name, a, 10, "concentration", 10)
        a.concentration_spell = SimpleNamespace(spell_name=name, effect="")
    elif name == "Quickened Fire Bolt":
        from engine.combat import castSpellTurn
        from dataclasses import replace

        if not castSpellTurn(a, replace(choice, name="Fire Bolt", type="Sdmg"), grid):
            return False
        spend(a, "Sorcery Points", 2)
        a._slot_spent = True
    elif name.startswith("Death Coil"):
        n = int(name.split()[-1].split("d")[0])
        spend(a, "Death Coil", n)
        amount = sum(rollDice(n, 8, grid))
        dk = level(a, "death_knight")
        if "heal" in name:
            takeHealing(a, target, amount + (dk if dk >= 14 else 0), grid)
        else:
            if not rollSave(target, "Constitution", 8 + a.proficiency + cha, grid):
                amount //= 2
            takeDmg(a, target, amount + (max(1, cha) if dk >= 14 else 0), grid, "Necrotic")
    elif name == "Shadowform":
        spend(a, "Channel Divinity")
        apply(a, name, a, 10)
    elif name == "Innate Sorcery":
        spend(a, name)
        apply(a, name, a, 10)
    elif name == "Hunter's Mark":
        from engine.persistent import end_concentration

        end_concentration(a, grid)
        spend(a, name)
        apply(target, name, a, 600)
        from types import SimpleNamespace

        a.concentration_spell = SimpleNamespace(spell_name=name, effect="")
    elif name == "Soul Cleave":
        spend(a, "Soul Fragments")
        amount = sum(rollDice(2 if level(a, "demon_hunter") >= 15 else 1, 12, grid)) + wis
        for other in units(grid):
            if (
                other is not a
                and nearby(a, other, grid, 10)
                and rollSave(other, "Dexterity", 8 + a.proficiency + wis, grid)
            ):
                takeDmg(a, other, amount, grid, "Psychic")
                if wis > 0:
                    takeHealing(a, a, wis, grid)
        for _ in range(a.twoAttacks):
            pair = next(
                (
                    (t, w)
                    for t in units(grid)
                    if t.alive and t not in allies(a, grid)
                    for w in a.weaponList
                    if nearby(a, t, grid, w.range)
                ),
                None,
            )
            if pair:
                resolve_strike(a, pair[0], pair[1], grid)
    elif name == "Lay on Hands":
        amount = min(a.resources[name], target.maxHealth - max(0, target.health))
        if not spend(a, name, amount):
            return False
        takeHealing(a, target, amount, grid)
    elif name == "Beacon of Light":
        spend(a, "Channel Divinity")
        apply(target, name, a, 10)
    elif name == "Luminous Barrier":
        spend(a, "Channel Divinity")
        for t in units(grid):
            if effect(t, "Atonement", a):
                temporary(t, level(a, "priest.discipline") + wis, name)
    elif name == "Holy Bolt":
        spend(a, "Channel Divinity")
        roll = rollDice(1, 20, grid)[0]
        if roll == 20 or (roll != 1 and roll + wis + a.proficiency >= target.ac):
            takeDmg(a, target, sum(rollDice(4 if roll == 20 else 2, 10, grid)) + wis, grid, "Radiant")
            ally = max(
                (x for x in allies(a, grid) if nearby(a, x, grid, 60)), key=lambda t: t.maxHealth - t.health
            )
            takeHealing(a, ally, sum(rollDice(1, 10, grid)) + wis, grid)
    else:
        return False
    return True


def score(actor, choice):
    """Role and cost preferences apply only to opt-in builds."""
    value = float(choice.mod)
    if value <= 0 or not getattr(actor, "builds", None):
        return value
    name = choice.name
    role = getattr(actor, "role", "Balanced")
    support = name in (
        "Luminous Barrier",
        "Battle Shout",
        "Ebon Might",
        "Bless",
        "Aid",
        "Shield of Faith",
        "Tremor Totem",
        "Wind Rush Totem",
        "Beacon of Light",
    )
    healing = (choice.type == "heal" and not support) or name.startswith(
        ("Death Coil heal", "Lay on Hands")
    )
    control = choice.type == "cc" or name in (
        "Earthbind Totem",
        "Chains of Ice",
        "Death Grip",
        "Demoralizing Shout",
    )
    if (
        (role == "Healer" and healing)
        or (role == "Controller" and control)
        or (role == "Support" and (healing or support))
        or (role == "Defender" and (support or name in ("Rage", "Bear Form", "Vampiric Blood")))
    ):
        value *= 1.5
    elif (role == "Striker" and choice.type == "Wdmg") or (role == "Blaster" and choice.numHit > 1):
        value *= 1.15
    if name == "Flurry":
        value *= 3
    if value < 100 and (actor.spells.get(name, {}).get("lvl") or choice.type == "feature"):
        value *= {"Conservative": 0.55, "Aggressive": 1.18, "All-in": 1.35}.get(
            getattr(actor, "strategy", "Balanced"), 1
        )
    return value


def recommend(actor, choices, grid):
    """Consider legal action/bonus pairs, then re-plan after the first resolves."""
    ranked = [(score(actor, c), c) for c in choices]
    if not getattr(actor, "builds", None):
        return max(
            ((v, i, c) for i, (v, c) in enumerate(ranked) if v > 0 or c.type == "dash"),
            default=(0, 0, None),
        )[2]
    # A weapon has the same hit probability whether used first or after a bonus action.
    adjusted = []
    strike_bonus = {}
    for value, first in ranked:
        if value <= 0 and first.type != "dash":
            continue
        if first.type == "Wdmg" and first.targets:
            victim = grid.arrayCenters.get(first.targets[0])
            w = next((w for w in actor.weaponList if w.name == first.name), None)
            if victim and w:
                hit = max(0.05, min(0.95, (21 + w.attackMod + actor.proficiency - victim.ac) / 20))
                value *= hit
                if (
                    w.attackType == "Melee"
                    and level(actor, "death_knight") >= 2
                    and actor.hasBonusAction
                    and (
                        actor.resources.get("Rune Strike")
                        or any(n for k, n in actor.spellSlots.items() if k != "0")
                    )
                ):
                    if actor.strategy != "Conservative":
                        strike_bonus[id(first)] = 9 * (1 - (1 - hit) ** (1 + actor.twoAttacks))
        adjusted.append((value, first))
    best, selected = -1, None
    for value, first in adjusted:
        follow = strike_bonus.get(id(first), 0)
        for worth, second in adjusted:
            if first.action_type == second.action_type or worth <= 0:
                continue
            a, b = (first, second) if first.action_type == "action" else (second, first)
            # Transformations, post-hit spells and companion commands change the available actions.
            if a.name.startswith("Scourge Strike") or (
                a.name == "Attack with Beast" and b.name == "Command Beast"
            ):
                continue
            if actor.spells.get(a.name, {}).get("lvl") and (
                actor.spells.get(b.name, {}).get("lvl") or b.name == "Quickened Fire Bolt"
            ):
                continue
            follow = max(follow, worth)
        total = value + follow
        if first.name in (
            "Innate Sorcery",
            "Hunter's Mark",
            "Rage",
            "Shadowform",
            "Bear Form",
            "Cat Form",
            "Bless",
        ):
            total += 1
        if total > best:
            best, selected = total, first
    return selected
