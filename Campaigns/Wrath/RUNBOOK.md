# Rebuild and tuning

## Start a game

Run **Play.cmd** from this folder, or run `python App/main.py --wrath` from the worktree root with the DMSim environment active. A packaged build uses `DMSim.exe --wrath`. Plain launches keep using the normal library.

1. Open **Wrath**. Read the chapter introduction before its first numbered page. Choose a session at the top. Its two stock enemy cards and trial results follow the scenes. Choose A or B at the bottom and press **Open in Encounter Builder**. Save any current builder edits first.
2. Use **Simulate Encounter** for a quick 10-run check in this app revision. Save a changed roster before starting combat with F5. Use a new name for variants. The guide lists the encounters present at launch. Reopen the app to pick up renamed entries or select them in the builder.
3. Run on the default 20-hex test map or change the image in the builder. Treat each step as 5 feet. Arrange tokens and mark scene features manually using the chapter measurements. The app does not script the duel, forced actions, hazards, pursuit, allies, phases, win triggers or those alternative endings. Stop when the objective is achieved. Use each session's retreat result if the party goes down.
4. Open **Campaign log** in the guide. Type directly into the template. Save explicitly before switching devices. Closing the main window also saves a changed log. Make a copy of the entire play folder before a rules migration. The log records decisions. Save active combats separately with the map's File menu.

The first launch seeds editable **play/** beside this guide. Packaged builds use **%LOCALAPPDATA%/DMSim/Wrath**. Only missing files are copied. The spell library, UI preferences and stock maps are shared with the regular app. The launcher's actor and encounter files are separate. Keep one editing window per campaign. The log and edits in play are private to this installation and ignored by Git. Token paths in play are absolute for the two image editors. After moving a checkout, restore missing portraits from the tokens folder.

## Read the numbers before running a boss

The report used Python 3.12 and DMSim revision 760a26e with this campaign's data. Each of 34 fights got 100 fresh starts through Encounter.preCombat and its combat2 loop. Actors are loaded by createPartyList and createMonsterList and deep-copied before each trial. The engine rolls placement and initiative on an open 20-hex map. Seed = 19019 + twice the session number + 1 for B, using Python and NumPy. Trials are independent of story progress. No recruited allies, hit dice spent earlier, outside healing, terrain, special sword effects or scripted cutoffs enter the estimate.

**Party wins** counts victories by elimination. **Down** means at least one PC was removed or finished at zero HP or lower. That can include a stabilized PC. It is not a death count. Mean rounds include cleanup and death saves. A result of 100/100 still leaves risk. With 100 trials, a rate near 50% has roughly ten percentage points of sampling uncertainty either way. Model differences matter more.

|Pressure|Rule applied from top to bottom|DM response|
|---|---|---|
|Brutal|Under 80% wins|Show the exit, give the recovery option, and demonstrate the alternate objective before initiative.|
|Hard|Under 95% wins or at least 60% down|Show the boss's preferred target and what breaks its plan.|
|Standard|At least 20% down|Use the listed layout and give the consequence time to land.|
|Easy|Remaining fights|Let the first clever solution work. Use the time for roleplay.|

The CR field is an approximate editor hint. These bands use the observed results. For example, the three-round evacuation at 08B can be won without spending nearly eight rounds fighting. At 17B all 100 trials ended with someone down, including many victories. Rescue Bolvar, free the souls and use the earned intervention before resorting to a full exchange.

### Replace the stand-ins

The three knight slots are Blood, Frost and Unholy. The Horde slots are Vanguard and Scout. These labels do not determine builds. All are **Fighter benchmarks** with two attacks, four melee roles and one ranged role when united. This worktree has no dedicated death knight class. No submitted sheets were assigned to the party. L05 entries are reused on both opening nights. Three shadows stand in for the compulsion during 03A. Do not load three full player sheets as hostile characters. The real five act together from 03B onward.

In Characters, create each actual PC or edit the corresponding level snapshot. Replace the relevant party entries in the builder and save. Repeat after major gear and spell changes. The player attack field excludes proficiency, which the engine adds. Enemy attack bonuses already include it. Ashbringer uses normal weapon statistics and unlocks the actions in the text. The simulation treats ranged supernatural attacks as single-target weapon attacks. All units occupy one hex, even large bosses. Distinct teal symbols identify heroes. Red crown, star, crosshair, claws and sword indicate brute, caster, ranged, fast and line roles.

**Important tabletop conversion.** In this revision engine/combat.py adds the result of classMeleeDmg to weapon damage. The Fighter path in model/player.py returns the original damage again. That doubles basic Fighter hits, including bow hits. The campaign deliberately leaves shared engine behavior intact. Enemy HP tuned against these stand-ins can be excessive at a physical table. Never apply this doubling to player dice at the table.

- Estimate your actual party's average damage in a round against the card's AC, including misses. Compare with the benchmark using two swings per character and twice each listed weapon's average plus modifier. For example, a level 5 knight against AC 15 hits on 8+, averaging about 27 damage per round before crits in this model. A normal 1d10+5 fighter with the same accuracy averages about 14. If your party deals half the benchmark damage, start at half printed enemy HP. Keep AC and attack bonus fixed. Recheck once players show their burst turns.
- For a party arriving depleted, start with one fewer minor foe or reduce solo HP by a quarter. On a solo with many attacks, spread them over the frontline and announce exposed targets. Use fixed damage to save time. Never require the party to kill the full lineup before accepting an objective. Use physical damage for mundane weapons, cold for ice, necrotic for soul attacks and lightning for storm effects. Use the listed ability scores for untrained saves.
- For an unusually strong party, first let smart preparation pay off. If routine victories persist, add 15% boss HP or bring a minor foe back in round two. Make one adjustment at a time and rerun. These tabletop adjustments are estimates outside the published trials.

## Reproduce or port

Run from **Campaigns/Wrath** with the repository's Python dependencies installed. In this nested worktree, the original environment's interpreter from this folder is `..\..\..\..\.venv\Scripts\python.exe`.

```powershell
python verify.py
python build.py --out rebuilt
python simulate.py --data rebuilt --trials 100 --report rebuilt/trials.md
python simulate.py --trials 200 04B 08B 17B
python build.py --offset 1 --out rebuilt/plus-one
python simulate.py --data rebuilt/plus-one --trials 100 13B
python simulate.py --data play --trials 100 17B
```

**verify.py** checks stock generation, level coverage, scene names, log persistence, tokens, all builder round trips, interactive actor loading and first map creation using a temporary save. **build.py** with no arguments rewrites stock data and cards, leaving play intact. **simulate.py** prints rows and writes Markdown only with --report. It accepts the authored roster format without allied NPCs. Use the in-app simulator for added allies. Rerun after engine changes. When publishing new stock, regenerate data with build.py, then run `python simulate.py --report trials.md` using 100 starts. The guide shows stock results even after edits. To start a clean copy, close the app and rename play to a dated backup before relaunching.

**Source of truth.** The three numbered chapters contain the scene rules, maps in words, clocks and consequences. roster.psv has one row per fight. Preserve its three-character ID across ports. A group such as `2 Iron Guard:m:Runeblade` means two figures sharing one definition. Commas separate groups. Codes m, f, r, b and c select line, fast, ranged, brute and caster respectively. Scale increases HP and damage, with the damage multiplier capped at 1.65. The compiler apportions the encounter budget by weight, two for a brute or caster and one otherwise. It scales attacks with active party size, HP with level and party size, accuracy every three levels and armor every four. See opposition() for rounding.

**Progression.** Night 01 and 02 use level 5. After that the expected level is the night number plus three. The offset changes expected levels across the generated copy, clamped to 5–20. Scaling happens when generating the data. Changing a PC's level in the editor does not automatically rewrite opponents. For a single off-level encounter, generate a separate offset copy, find that ID in its cards.md and transfer those monster values to the editable campaign. Run the simulation again with the real characters.

**Porting contract.** encounters.json maps display names to ordered party, npcs and enemies arrays, numHexes and mapImage. Preserve repeated enemy names. Resolve each occurrence to a fresh instance. newChars.json maps character names to snapshots. monsters.json maps fight-prefixed names to enemy records. Multiattack keys must match weapon names exactly. The six modDict entries are ability scores. The independent data/cards.md records every count, defense, speed, attack, dice expression, fixed damage and ability score even if the JSON schema disappears.

**App boundary.** App/main.py selects the three stores and points both interactive loading and simulation at the same directory. guide.py supplies the chapter reader, notes and builder selection. DMSim.spec includes the stock files, tokens and Markdown. When integrating into another branch keep that branch's default storage path and pass the campaign directory through its store and actor loaders. Keep the trial adapter isolated in simulate.py. Recheck its winner and down semantics if the engine changes.
