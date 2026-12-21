# Warcraft party playtests

The test team ran 39 scenarios with eight fixed seeds each (7300 through 7307). All 312 trials finished within the 60-round limit. The harness checked 4,566 turns and 5,523 resolved actions for duplicate budgets, actor state, spell slots and report consistency. One approach ended when an opportunity attack dropped Throbis before he could strike. His attack was correctly withheld. There were zero unexplained rejections.

## Solo results

Each entry counts wins out of eight. Each character begins with full resources. The Hunter is the editable draft. Throbis starts with AC 11 and no rune weapon. Compare these cases again when equipment is known.

| Character | Orc at 10 ft | Two goblins at 75 ft | Veteran at 35 ft | Edwin VanCleef at 10 ft |
| --- | ---: | ---: | ---: | ---: |
| Ilnar | 8 | 8 | 8 | 7 |
| Dedun | 8 | 8 | 8 | 6 |
| Le Stryge | 8 | 8 | 6 | 5 |
| Throbis Warcroft | 8 | 8 | 1 | 0 |
| Marksmanship Hunter | 8 | 8 | 7 | 0 |

## Party results

Distance is the nearest starting gap between occupied hexes. Deadmines uses Edwin VanCleef, Gilnid, a Goblin Hexer and a Scout Captain. The depleted party starts at 60% HP with no temporary HP, one first-level slot per caster, no higher slots and at most one use per resource.

| Opposition | Gap | Wins out of 8 | Mean rounds |
| --- | ---: | ---: | ---: |
| Eight goblins | 30 ft | 8 | 1.0 |
| Three ogres | 20 ft | 8 | 1.4 |
| Three ogres, spread | 75 ft | 8 | 2.0 |
| Mage and two veterans | 60 ft | 8 | 2.1 |
| Two wights and three ghouls | 20 ft | 8 | 1.6 |
| Three fire elementals | 45 ft | 8 | 3.4 |
| Adult silver dragon | 45 ft | 8 | 3.8 |
| Two fire giants | 60 ft | 8 | 7.1 |
| Three mages and two veterans | 75 ft | 5 | 2.8 |
| Deadmines, depleted | 45 ft | 8 | 4.9 |
| Deadmines, fresh | 45 ft | 8 | 3.8 |
| Two death knights and two scout captains | 10 ft | 0 | 4.8 |
| Frost wyrm, aspirant and servant | 40 ft | 0 | 4.4 |
| Abomination, Festergut and Rotface | 25 ft | 0 | 6.2 |
| Three questing knights | 60 ft | 2 | 6.8 |
| Archpriest, spy master, scout captain and goblin hexer | 75 ft | 6 | 8.8 |
| Princes Keleseth, Taldaram and Valanar | 60 ft | 0 | 3.0 |
| Lich King Arthas | 30 ft | 0 | 7.5 |
| Onyxia, goblin hexer and scout captain | 40 ft | 0 | 5.1 |

## Interpretation

These are repeatable automated checks under one decision policy. Eight samples cannot establish encounter balance. The group won every Deadmines trial, but depleted characters took longer. The close ambush and the princes were consistently lethal. Review the draft Hunter and Throbis before using these results to tune the campaign.

Stat corrections apply in memory to matching legacy data. The simulator now reads explicit damage defenses and saving throws from Warcraft stat blocks and corrects placeholder attacks for ten legacy opponents. The tests check mixed attack sequences and distinguish resistance from immunity. They do not validate every monster feature. In particular, the silver dragon result does not establish difficulty with its full breath, fright and legendary options. The current engine also approximates flight, mount placement and target selection.

Run `python tools/campaign_battery.py --trials 8 --seed 7300` from this worktree. Add `--case party-elementals --trace` to inspect Ilnar's damage choices. Use `--case party-plague --trials 1 --seed 7307 --trace` to reproduce the interrupted attack. The source data remains unchanged.
