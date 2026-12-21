# Running a Warcraft encounter

Use **Launch Warcraft.cmd** in this worktree. It starts the packaged build with campaign data under `WarcraftProfile/DMSim/Campaign`. Keep the executable and its adjacent `_internal` folder together. Opening the executable directly uses your normal installed DMSim campaign. The source app uses this checkout's data. These three locations do not synchronize. Keep a copy of the profile outside the worktree before removing the checkout.

Open the character editor. Under **Quick Build**, select an **Example** and press **Fill sheet**. Review the sheet before **Save and add to party**. Repeat for the other players. Save the encounter once you have chosen the opposition and map. Examples are opt-in and the loader leaves existing rosters alone.

| Example at level 5 | HP | AC | Check before play |
| --- | ---: | ---: | --- |
| Ilnar, Devastation Evoker | 39 | 18 | Metamagic automation covers Quickened Fire Bolt only. |
| Dedun, Unholy Death Knight | 59 | 18 | Confirm the rune weapon. The lance is listed first. |
| Le Stryge, Blood Death Knight | 38 | 16 | Check the greatsword and starting resources. |
| Throbis Warcroft, Frost Death Knight | 39 | 11 | Only Unarmed Strike is on the sheet. Add the actual weapon and verify armor before estimating difficulty. |
| Marksmanship Hunter (draft) | editable | editable | Replace the sample equipment and review Archery, Colossus Slayer, Hunter's Mark and Freezing Trap. |

For a new build select a specialization and level instead. The defaults provide a starting point. Review abilities, weapons, spell selections, role, strategy and reaction preferences. Use resource overrides for an adventuring day already in progress. Presets are transcribed combat profiles, with no dependency on the source PDFs.

## What the simulation means

The editor, turn controls and simulations share character definitions and combat rules. The AI reconsiders options after resolving an action. Strategy and role are preferences. A trial tests one policy and starting position. Check the coverage notes and **Manual or partial** spells before relying on the win rate. Manual effects are not fully valued by the simulation. Examples include Mass Polymorph, Summon Undead, mounts, weapon mastery and some feats. Companion movement and statistics are approximate. Legacy records remain readable. Corrected attacks and spell slots can change past encounter odds.

## Developer checks

Run `python -m unittest discover -s tests` with `QT_QPA_PLATFORM=offscreen`. Run the four top-level test scripts separately. The seeded smoke suite runs each of 40 presets at levels 5 and 17 and one party scenario. These tests check execution and state reset, not encounter balance. For a Windows rebuild use `pyinstaller --distpath dist-verified DMSim.spec` in a clean build location. The launcher prefers dist-verified over dist.

An intermediate local benchmark of ten Adrel versus Goblin trials rose from about 12 to 23 ms, with about 20% more time per round. The rules changes also increased round count. Recheck throughput on larger encounters before scheduling large batches.
