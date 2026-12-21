"""Seeded, repeatable campaign playtests. Run from the repository root.

python tools/campaign_battery.py --trials 10 --seed 7300
python tools/campaign_battery.py --case party-casters --trials 1 --trace

Every trial uses its own RNG seed, map copy and combatants. No saved campaign
or catalog is modified. The report is a regression aid, not a balance estimate.
"""

import argparse
import json
import os
import random
import sys
import tempfile
from collections import Counter
from copy import deepcopy
from pathlib import Path
from statistics import mean
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import combat
from engine.size_utils import actor_to_actor_distance, get_actor_anchor, hex_count
from model.character_builder import EXAMPLES
from model.map import Map
from model.monster import createMonsterList
from model.player import createPartyList
from model.Simulation import encounterSim as simulation
from model.Simulation.encounterSim import Encounter


def cases():
    for name in EXAMPLES:
        slug = name.split()[0].lower()
        yield slug + "-close", [name], ["Orc"], 10, False
        yield slug + "-far", [name], ["Goblin"] * 2, 75, False
        yield slug + "-elite", [name], ["Veteran"], 35, False
        yield slug + "-duel", [name], ["Edwin VanCleef"], 10, False
    for slug, foes, gap, spread in [
        ("swarm", ["Goblin"] * 8, 30, False),
        ("ogres", ["Ogre"] * 3, 20, False),
        ("ogres-far", ["Ogre"] * 3, 75, True),
        ("casters", ["Mage", "Veteran", "Veteran"], 60, True),
        ("undead", ["Wight"] * 2 + ["Ghoul"] * 3, 20, True),
        ("elementals", ["Fire Elemental"] * 3, 45, False),
        ("dragon", ["Adult Silver Dragon"], 45, True),
        ("giants", ["Fire Giant"] * 2, 60, True),
        ("elite", ["Mage"] * 3 + ["Veteran"] * 2, 75, True),
        ("depleted", ["Edwin VanCleef", "Gilnid", "Goblin Hexer", "Scout Captain"], 45, True),
        ("deadmines", ["Edwin VanCleef", "Gilnid", "Goblin Hexer", "Scout Captain"], 45, True),
        ("ambush", ["Death Knight"] * 2 + ["Scout Captain"] * 2, 10, True),
        ("frost", ["Frost Wyrm", "Death Knight Aspirant", "Servant of the Throne"], 45, True),
        ("plague", ["Abomination", "Festergut", "Rotface"], 30, True),
        ("onslaught", ["Questing Knight"] * 3, 60, True),
        ("siege", ["Archpriest", "Spy Master", "Scout Captain", "Goblin Hexer"], 75, True),
        ("council", ["Prince Keleseth", "Prince Taldaram", "Prince Valanar"], 60, True),
        ("arthas", ["Lich King Arthas"], 30, True),
        ("onyxia", ["Onyxia", "Goblin Hexer", "Scout Captain"], 45, True),
    ]:
        yield "party-" + slug, list(EXAMPLES), foes, gap, spread


def prepare(names, foes, gap, spread, *, depleted=False):
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "newChars.json").write_text(json.dumps(EXAMPLES))
        players = createPartyList(names, folder + os.sep)
    enemies = createMonsterList(foes, str(ROOT / "actors" / "savedObjs") + os.sep)
    grid = Map(20, [], [])
    grid.party, grid.enemy = players, enemies
    for i, a in enumerate(players + enemies):
        combat.reset_actor(a)
        a.actor_id = i
    for team, y in [(players, 6), (enemies, 6 + 2 * (gap // 5))]:
        for i, actor in enumerate(team):
            x = ([6, 2, 10, 4, 8] if spread or hex_count(actor) > 1 else [6, 5, 7, 4, 8, 3, 9, 2])[i]
            coord = (x, y + x % 2)
            grid.repositionActor(actor, coord)
            if get_actor_anchor(actor, grid) != coord:
                raise AssertionError(f"Cannot place {actor.name} at {coord}")
    # A late encounter before resting: one first-level slot and one charge
    # per feature, no higher slots, no starting temporary HP, 60% HP.
    if depleted:
        for a in players:
            a.health = int(0.6 * a.maxHealth)
            a.temp_hp, a.temp_source = 0, ""
            for tier in a.spellSlots:
                if tier != "0":
                    a.spellSlots[tier] = int(tier == "1")
            for key, remaining in a.resources.items():
                a.resources[key] = min(1, remaining)
    return grid


def snapshot(grid):
    return [
        (
            a.name,
            a.health,
            a.maxHealth,
            getattr(a, "temp_hp", 0),
            a.speed,
            get_actor_anchor(a, grid),
            deepcopy(getattr(a, "spellSlots", {})),
            deepcopy(getattr(a, "resources", {})),
            len(getattr(a, "effects", ())),
        )
        for a in grid.party + grid.enemy
    ]


def check(actor):
    if actor.health > actor.maxHealth or getattr(actor, "temp_hp", 0) < 0:
        raise AssertionError(f"{actor.name}: invalid HP")
    for pool, cap in [("spellSlots", "maxSpellSlots"), ("resources", "resource_max")]:
        for name, amount in getattr(actor, pool, {}).items():
            extra = getattr(actor, "created_slots", {}).get(name, 0) if pool == "spellSlots" else 0
            if not 0 <= amount <= getattr(actor, cap)[name] + extra:
                raise AssertionError(f"{actor.name}: invalid {pool} {name} = {amount}")


def trial(grid, seed, trace=False):
    random.seed(seed)
    np.random.seed(seed)
    before = snapshot(grid)
    initial_slots = {a.name: dict(a.spellSlots) for a in grid.party}
    events = []
    actions, rejected = Counter(), Counter()
    perform = combat.doAction
    begin = simulation.begin_turn
    tick = simulation.tick_persistent_spells
    took_turn, paid = set(), set()
    turns = rounds = interrupted = 0
    roster = {}

    def track_begin(actor, current):
        nonlocal turns
        if actor.actor_id in took_turn:
            raise AssertionError(f"{actor.name} started twice in round {rounds + 1}")
        took_turn.add(actor.actor_id)
        roster.update({a.name: a for a in current.party})
        turns += 1
        current.combatLog = events.append
        events.append(f"round {rounds + 1} actor {actor.actor_id}: {actor.name}")
        return begin(actor, current)

    def track_round(current):
        nonlocal rounds
        took_turn.clear()
        paid.clear()
        rounds += 1
        return tick(current)

    def observe(actor, current, choice):
        nonlocal interrupted
        before_hp = actor.health
        current.combatLog = events.append
        budget = combat._budget(choice)
        available = getattr(actor, budget)
        result = perform(actor, current, choice)
        if result and (not available or getattr(actor, budget)):
            raise AssertionError(f"{actor.name}: {choice.name} violated {budget}")
        action_key = actor.actor_id, budget
        if result and action_key in paid:
            raise AssertionError(f"{actor.name} paid {budget} twice in round {rounds + 1}")
        label = f"{actor.name}/{choice.name}"
        if result:
            paid.add(action_key)
            actions[label] += 1
        elif before_hp > 0 and actor.health <= 0 and choice.type == "Wdmg":
            # An opportunity attack during approach can prevent the attempted strike.
            if getattr(actor, budget) != available:
                raise AssertionError("Interrupted attack consumed an action")
            interrupted += 1
            events.append(f"Interrupted {label} by damage while approaching")
        else:
            rejected[label] += 1
            events.append(f"Rejected {actor.name}: {choice.name}, targets {choice.targets}")
        for member in current.party:
            check(member)
        return result

    with (
        patch.object(combat, "doAction", observe),
        patch.object(Encounter, "printEncounterStats"),
        patch.object(simulation, "begin_turn", track_begin),
        patch.object(simulation, "tick_persistent_spells", track_round),
    ):
        enc = Encounter(grid.party, [], grid.enemy, 1, prepared_map=grid, max_rounds=60)
    if before != snapshot(grid):
        raise AssertionError("Prepared encounter changed")
    if trace:
        for line in events:
            print(line)
    stats = enc.combatStats[0]
    if [r["name"] for r in stats["party_stats"]] != [a.name for a in grid.party]:
        raise AssertionError("Party report mismatch")
    if sum(line.startswith("Action: ") for line in events) != sum(actions.values()):
        raise AssertionError("Combat log disagrees with resolved actions")
    if rounds != stats["turns"]:
        raise AssertionError("Round count disagrees with report")
    for record in stats["party_stats"]:
        member = roster[record["name"]]
        check(member)
        for level, count in initial_slots[member.name].items():
            if record["spell_slots_used"][level] != count - member.spellSlots[level]:
                raise AssertionError(f"{member.name}: level {level} slot report mismatch")
        if (
            record["final_health"] != max(0, member.health)
            or record["spell_slots_remaining"] != member.spellSlots
        ):
            raise AssertionError(f"{member.name}: inconsistent trial record")
    pressure = Counter(
        turns=turns,
        actions=sum(actions.values()),
        trials=1,
        interrupted=interrupted,
        losses=int(stats["winner"] == "Enemy"),
        downed=sum(not r["is_alive"] for r in stats["party_stats"]),
        empty=sum(not any(v for k, v in a.spellSlots.items() if k != "0") for a in roster.values()),
        net_slots=sum(sum(r["spell_slots_used"].values()) for r in stats["party_stats"]),
    )
    return stats["winner"], stats["turns"], actions, rejected, pressure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=7300)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--trace", action="store_true")
    parser.add_argument("--case", choices=[row[0] for row in cases()])
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("Need at least one trial.")
    failed = False
    all_actions, failures, audit = Counter(), Counter(), Counter()
    for slug, names, foes, gap, spread in cases():
        if args.case and args.case != slug:
            continue
        grid = prepare(names, foes, gap, spread, depleted=slug == "party-depleted")
        nearest = min(actor_to_actor_distance(a, b, grid) * 5 for a in grid.party for b in grid.enemy)
        results, rounds = Counter(), []
        for seed in range(args.seed, args.seed + args.trials):
            try:
                winner, duration, actions, rejected, pressure = trial(grid, seed, args.trace)
            except Exception as exc:
                print(f"{slug} seed {seed} ERROR {exc!r}", flush=True)
                if args.trace:
                    raise
                failed = True
                continue
            if winner == "Inconclusive":
                print(f"{slug} seed {seed} stalled", flush=True)
                failed = True
            audit.update(pressure)
            results[winner] += 1
            rounds.append(duration)
            all_actions.update(actions)
            failures.update(rejected)
            if rejected:
                print(f"{slug} seed {seed} rejected {dict(rejected)}")
        print(
            f"{slug:22} {nearest:3.0f} ft  {dict(results)}  mean rounds {mean(rounds or [0]):.1f}",
            flush=True,
        )
    print("Audit", dict(audit))
    print(
        "Resolved", sum(all_actions.values()), "rejected", sum(failures.values()), failures.most_common(12)
    )
    for name in EXAMPLES:
        print(name, {k.split("/", 1)[1]: n for k, n in all_actions.items() if k.startswith(name + "/")})
    return int(failed or bool(failures))


if __name__ == "__main__":
    sys.exit(main())
