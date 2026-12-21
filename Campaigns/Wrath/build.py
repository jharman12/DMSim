"""Compile the authored roster into DMSim's three editable stores."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROLES = ["Blood", "Frost", "Unholy", "Vanguard", "Scout"]


def hero(level, role):
    ranged = role == "Scout"
    ability = 4 if level < 8 else 5
    gear = level // 6
    power = ability + gear
    weapon = dict(name="War bow" if ranged else "War blade",
                  type="Ranged" if ranged else "Melee", range=90 if ranged else 5,
                  attack_mod=power, damage_mod=power + level // 3,
                  dice_count=1, dice_type="d8" if ranged else "d10")
    return {"name": f"L{level:02} {role}", "class": "Fighter", "level": level,
            "hp": 4 + (8 if ranged else 9) * level, "ac": (16 if ranged else 18) + gear,
            "size": "Medium", "image": f"/Campaigns/Wrath/tokens/{role}.svg", "weapons": [weapon], "known_spells": [],
            "mods": dict(str=12 if ranged else 10+2*ability, dex=10+2*ability if ranged else 12,
                         con=14 if ranged else 16, int=10, wis=12, cha=10)}


def opposition(row, level, count):
    groups = []
    for spec in row["opposition"].split(","):
        label, role, attack = spec.split(":")
        number, name = label.split(" ", 1)
        groups.append((int(number), name, role, attack))
    total = sum(n * (2 if role in "bc" else 1) for n, _, role, _ in groups)
    scale = float(row["scale"])
    for n, name, role, attack in groups:
        boss = role in "bc"
        ranged = role in "rc"
        share = (2 if boss else 1) / total
        hp = round(count * (40 + level * 3.2) * share * scale)
        swings = max(1, round(share * count * 1.4))
        damage = count * (5 + 2.25 * level) * share * min(scale, 1.65) / swings
        dice = max(1, int(damage / 5))
        weapon = dict(name=attack, attackType="Ranged" if ranged else "Melee",
                      range=60 if ranged else (10 if boss else 5),
                      attackMod=5 + level // 3 + int(boss),
                      diceType=[8], diceCount=[dice], dmgMod=max(0, round(damage - dice * 4.5)))
        key = row["id"] + " " + name
        record = dict(name=key, hp=hp, ac=13 + level // 4 + int(role in "mb"),
                      speed=40 if role == "f" else 30, size=25, image=f"/Campaigns/Wrath/tokens/{role}.svg",
                      modDict=dict(Strength=18 if boss else 14, Dexterity=16 if ranged else 12,
                                   Constitution=16, Intelligence=14 if ranged else 10, Wisdom=12, Charisma=12),
                      cr=str(max(1, round(level * count * share / 3))),
                      weaponList=[weapon], multiAttack={attack: swings},
                      spells={}, spellAttackMod=0, legRes=0, legActions=[0, []])
        yield n, record


def compile_pack(offset=0):
    heroes, monsters, fights = {}, {}, {}
    with (HERE / "roster.psv").open(encoding="utf-8-sig") as file:
        for row in csv.DictReader(file, delimiter="|"):
            code = row["id"]
            session = int(code[:2])
            level = min(20, max(5, max(5, session + 3) + offset))
            roles = ROLES
            if session <= 2:
                roles = ROLES[:3] if code.endswith("A") else ROLES[3:]
            elif code == "03A":
                roles = ROLES[3:]
            party, enemies = [], []
            for role in roles:
                pc = hero(level, role)
                heroes[pc["name"]] = pc
                party.append(pc["name"])
            for n, enemy in opposition(row, level, len(party)):
                monsters[enemy["name"]] = enemy
                enemies.extend([enemy["name"]] * n)
            name = f"{code} L{level:02} - {row['title']}"
            fights[name] = dict(name=name, party=party, npcs=[], enemies=enemies,
                                numHexes=20, mapImage="App/Maps/TestingMap.webp")
    return {"newChars": heroes, "monsters": monsters, "encounters": fights}


def cards(pack):
    lines = ["# Enemy cards", "",
             "One row per enemy type. HP and attacks are per creature. Distances are feet. "
             "Resolve each attack separately. Scores follow STR, DEX, CON, INT, WIS, CHA. "
             "For a quicker table game use the fixed damage in parentheses. "
             "These are the stock simulation values. See Rebuild and tuning for tabletop adjustments.", ""]
    for title, fight in pack["encounters"].items():
        lines += ["## " + title, "", "|Count|Enemy|AC|HP|Speed|Attack|Scores|",
                  "|---|---|---|---|---|---|---|"]
        for key, n in Counter(fight["enemies"]).items():
            m = pack["monsters"][key]
            w = m["weaponList"][0]
            dice, sides, mod = w["diceCount"][0], w["diceType"][0], w["dmgMod"]
            average = dice * (sides + 1) // 2 + mod
            attack = (f"{m['multiAttack'][w['name']]} × {w['name']} +{w['attackMod']}, "
                      f"{w['attackType'].lower()} {w['range']} ft, {dice}d{sides}+{mod} ({average})")
            scores = "/".join(map(str, m["modDict"].values()))
            lines.append(f"|{n}|{key[4:]}|{m['ac']}|{m['hp']}|{m['speed']}|{attack}|{scores}|")
        lines.append("")
    return "\n".join(lines)


def export(folder, offset=0):
    folder.mkdir(parents=True, exist_ok=True)
    pack = compile_pack(offset)
    for name, data in pack.items():
        (folder / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    (folder / "cards.md").write_text(cards(pack), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=HERE / "data")
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    export(args.out, args.offset)
