# Running a Warcraft encounter

Use **Launch Warcraft.cmd** in this worktree. It starts the packaged build with campaign data under `WarcraftProfile/DMSim/Campaign`. Keep the executable and its adjacent `_internal` folder together. Opening the executable directly uses your normal installed DMSim campaign. The source app uses this checkout's data. These three locations do not synchronize. Keep a copy of the profile outside the worktree before removing the checkout.

Open the character editor. Under **Quick Build**, select an **Example** and press **Fill sheet**. Review the sheet before **Save and add to party**. Repeat for the other players. Save the encounter once you have chosen the opposition and map. Examples are opt-in and the loader leaves existing rosters alone.

| Example at level 5 | HP | AC | Check before play |
| --- | ---: | ---: | --- |
| Ilnar, Devastation Evoker | 39 | 18 | Review Quickened and Transmuted Spell, lineage and free casts. |
| Dedun, Unholy Death Knight | 59 | 18 | Confirm the rune weapon. The lance is listed first. |
| Le Stryge, Blood Death Knight | 38 | 16 | Check the greatsword and starting resources. |
| Throbis Warcroft, Frost Death Knight | 39 | 11 | Only Unarmed Strike is on the sheet. Add the actual weapon and verify armor before estimating difficulty. |
| Marksmanship Hunter (draft) | editable | editable | Replace the sample equipment and review Archery, Colossus Slayer, Hunter's Mark and Freezing Trap. |

For a new build select a specialization and level instead. The defaults provide a starting point. Review abilities, weapons, spell selections, role, strategy and reaction preferences. Use resource overrides for an adventuring day already in progress. Presets are transcribed combat profiles, with no dependency on the source PDFs.

## What the simulation means

The editor, turn controls and simulations share character definitions and combat rules. The AI reconsiders options after resolving an action. Strategy and role are preferences. A trial tests one policy and starting position. Check the coverage notes and **Manual or partial** spells before relying on the win rate.

- Ilnar can spend Sorcery Points on eligible spell variants and create slots. **Convert to SP** by a spell level exchanges a slot for points. Free lineage casts, healing dice and short-rest restoration are separate resources. [Arcane Pulse](https://www.mace-compendium.com/spells/arcane-pulse/) uses the supplementary description. Light, Mage Hand and Message remain table decisions. Detect Magic tracks concentration. Gust of Wind approximates movement, and the map has no elevation.
- Death Knights use a rune weapon selected by name. Without one, explicitly prepared spells remain available and rune benefits are inactive. Masteries in the four sheets cover Topple, Cleave, Graze and Vex. Dedun defaults to the lance. Command uses Grovel. Le Stryge can follow up with Spiritual Weapon or share damage through Warding Bond. The simulator assumes necessary components are available. Throbis can use Shining Smite, Pack Fighting, Touch of the Grave and Will of the Forsaken while unarmed.
- For an existing steed, enter **Undead** under **Summoned steed**. The default is no mount. This models a level 2 summoning with an adjacent Large token, linked movement, Life Bond and Ghostly Stride. A clear landing is required. The special powers of Celestial, Fey and Fiend mounts remain manual. Summon Undead uses a skeletal spirit at eligible levels.
- The Hunter's Archery bonus is included in the preset bow attack modifier. Hunter's Mark can transfer after the target falls. Hunter's Lore reports recorded defenses. The longbow slows on a damaging hit. Ensnaring Strike uses an attack action and spends the bonus action and slot on a hit. Freezing Trap requires a valid placement. The final player build is unknown.
- Existing saved characters retain their earlier selections. To use new example traits, use **Fill sheet** on a new character and compare with your saved build. Saved mid-combat sessions retain their actor snapshots. Start a fresh encounter to use corrected catalog data.

Noncombat powers, ten-minute rituals and situational actions such as gliding require table adjudication. Other specializations still have partial coverage, including Mass Polymorph and approximate beast and imp behavior. Monster special abilities, recharge actions, legendary actions and spells may differ from the full stat block. The automated trials measure the modeled encounter. They cannot predict how a human group will play.

## Developer checks

Run `python -m unittest discover -s tests` with `QT_QPA_PLATFORM=offscreen`. Run the four top-level test scripts separately. The smoke suite runs 40 presets at levels 5 and 17 and one party scenario. Reproduce the campaign trials with `python tools/campaign_battery.py --trials 8 --seed 7300`. Inspect a turn log with `--case party-plague --seed 7307 --trials 1 --trace`. For a Windows rebuild use `pyinstaller --distpath dist-party DMSim.spec` in a clean build location. The launcher prefers dist-party.

An intermediate local benchmark of ten Adrel versus Goblin trials rose from about 12 to 23 ms, with about 20% more time per round. The rules changes also increased round count. Recheck throughput on larger encounters before scheduling large batches.
