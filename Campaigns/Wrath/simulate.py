"""Seeded trials using the application's combat loop and on-disk stores."""
import argparse
import json
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from pathlib import Path

import numpy as np
from build import HERE

sys.path.insert(0, str(HERE.parents[1]))
from model.monster import createMonsterList
from model.player import createPartyList
from model.Simulation.encounterSim import Encounter


def run(job):
    fight, path, trials, seed = job
    code = fight["name"][:3]
    seed += int(code[:2]) * 2 + int(code[2] == "B")
    random.seed(seed)
    np.random.seed(seed)
    party = createPartyList(fight["party"], path)
    enemies = createMonsterList(fight["enemies"], path)
    if len(party) != len(fight["party"]) or len(enemies) != len(fight["enemies"]) or fight["npcs"]:
        raise ValueError(f"Check the roster for {code}")
    # Bypass the constructor's global encounter.out and reset all actors every trial.
    sim = Encounter.__new__(Encounter)
    sim.winners, sim.combatStats, sim.partyState = [], [], []
    for _ in range(trials):
        sim.preCombat(deepcopy(party), [], deepcopy(enemies))
    wins = sum(s["winner"] == "Party" for s in sim.combatStats)
    down = sum(s["any_deaths"] for s in sim.combatStats)
    rounds = sum(s["turns"] for s in sim.combatStats) / trials
    band = ("Brutal" if wins / trials < .80 else "Hard" if wins / trials < .95 or down / trials >= .60
            else "Standard" if down / trials >= .2 else "Easy")
    return f"|{fight['name']}|{band}|{wins}|{down}|{rounds:.1f}|"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=100)
    parser.add_argument("--seed", type=int, default=19019)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--data", type=Path, default=HERE / "data")
    parser.add_argument("--report", type=Path)
    parser.add_argument("ids", nargs="*")
    args = parser.parse_args()
    fights = json.loads((args.data / "encounters.json").read_text(encoding="utf-8"))
    jobs = [(f, str(args.data.resolve()) + os.sep, args.trials, args.seed)
            for f in fights.values() if not args.ids or f["name"][:3] in args.ids]
    lines = ["# Combat trials", "", f"{args.trials} fresh starts per fight. Base seed {args.seed}.",
             "", "|Fight|Pressure|Party wins|At least one PC down at end|Mean rounds|", "|---|---|---|---|---|"]
    with ProcessPoolExecutor(args.workers) as pool:
        for line in pool.map(run, jobs):
            print(line, flush=True)
            lines.append(line)
    if args.report:
        args.report.write_text("\n".join(lines) + "\n", encoding="utf-8")
