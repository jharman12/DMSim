# DMSim usability and engineering review

**Start with the encounter the DM is preparing.** At 1280 × 720 the first screen of the builder shows the saved list, five actions, a resume button and the start of map settings. The party, enemies and difficulty are below the fold. Worse, the list and the form can describe different fights. Make the visible draft the single source for preview, save, simulation and play.

[Try the encounter concept](encounter-concept.html) in a browser beside the repository's App/Maps directory. Add one Ogre to the default ambush, observe the estimate, and review the roster without saving. This is a layout study with sample parties and a small fixed catalog. Save uses the current browser tab if storage is available. It never reads campaign saves or runs combat.

## First release priorities

Each row doubles as a regression test. Source lines refer to the reviewed working tree based on 760a26e.

| Priority | Reproduction and observed failure | Change and acceptance test |
|---|---|---|
| 1 · Resume | Spend both actions, save mid-turn, reload. Both become available. Paint fog and a wall before play, save and restore. Only the wall survives. The map view can still point at the temporary encounter. | Separate rendering from beginning a turn. Persist fog, bind the view and controller to one restored session, and restore before displaying the player view. Assert identical actions, actor IDs, positions, fog and effects after redraw. App/TestingMap.py 4499–4543, App/main.py 742–749, model/Interactive/interactiveEncounter.py 130–141. |
| 1 · Initiative | In order A, B, C, D with B active, remove dead A. Next advances to D, skipping C. | Track the active combatant by ID and choose its next surviving successor. Test deaths before, during and after the active slot, including round wrap. model/Interactive/interactiveEncounter.py 76–97, 224. |
| 1 · Duplicate enemies | Record two Goblins starting at different hexes. The second overwrites the first's history. Health snapshots and manual control also use names. | Give each placed actor a persistent ID distinct from its catalog ID. Show Goblin 1 and Goblin 2 consistently. Test movement, HP, manual control, undo and resume independently. App/TestingMap.py 4129–4148, controller.py 104–110, 193–204. |
| 1 · Launch | Save then Start requests another selection. Select a saved group of 20 Goblins, change to one, then Start. The saved 20 launch while Simulate reads one. An empty named encounter can reach an IndexError. | Start and Simulate consume the same validated draft. Saving preserves selection. Allow empty preparation, disable combat until valid, and validate before closing an existing session. App/main.py 668–728, 786–798, 1715–1728, App/TestingMap.py 5238. |
| 1 · Difficulty | One CR 2 Ogre shows 2.0. Two show 0.0 and None. The lookup uses the rendered name including quantity. | Store structured rows with catalog ID and count. Expand once for the calculator and engine. Test one, two, twenty, fractional CR and mixed groups. Display ¼ accurately. App/main.py 527–570, 633–650, 775–784. |
| 1 · Catalog | Construct each of 246 selectable entries individually. 20 lack weaponList, including Zombie and Mimic. Another 13 lack ac, including Prone and Longbow. Unknown typed names can silently disappear. | Validate at import, show incomplete records in a repair list, retain original data, and restrict combat to loadable records. Report every unresolved entry inline. App/monsterWindow.py 65, App/main.py 343–346, model/monster.py 298–350. |
| 2 · Creation | Save a new character. It appears in the character editor but the party picker still returns index −1. | Emit a catalog change signal and refresh searchable models in place. Offer Save and add to party. Keep the current draft and selections. App/newCharWindow.py 744–809, App/main.py 343–346, 1597–1606. |
| 2 · Simulation | The dialog runs ten trials synchronously. Cancel only returns from the progress callback. Progress can fall from 95 to 90. A new Map(20) ignores authored geometry and spawns. | Label today's result Quick estimate and show trial count and assumptions. Add Use prepared map only when it takes the same layout as play. Run in an isolated worker with cancellation checked each round, a round cap, and an explicit inconclusive count. App/main.py 800–836, model/Simulation/encounterSim.py 98–105. |

## Make preparation shorter

1. **Return to the table.** On first launch show New encounter, recent drafts and Resume combat. On later launches offer the last party and last map. Keep characters, monsters and spells in a compact library. Let a DM duplicate a prior encounter without copying live damage or spent resources.
2. **Build around the party.** Keep party, enemies, map preview and estimate together. Add enemies by typing and pressing Enter. Use inline quantity controls, optional allies and a persistent footer with Save draft, Simulate and Open map. Save should be quiet with a visible saved indicator. Move Delete into a menu with Undo. Wire the advertised Ctrl+S and F5 shortcuts to the same actions as the buttons (App/main.py 213, 221, 1620–1625).
3. **Reduce initial data entry.** Give new characters a class row and sensible editable HP and AC defaults. Show which fields are required for tracking versus automated play. Collapse spells, portraits and advanced mechanics until requested. Check duplicate class rows before converting to a dictionary. Reuse weapon and spell presets across editors.
4. **Prepare a map once.** Save a reusable scene with image, grid, walls, fog and token starts. Preview grid scale while editing. On a 1600 × 900 test image, Num Hexes 20 yielded 23 first-column rows and cells extending below the image. Define the dimension explicitly and share geometry between preview, map and simulation. A missing asset should show Relink and Use default, with no silent substitution. App/main.py 44–52, 447–461, App/TestingMap.py 2250–2309.
5. **Keep combat readable.** Put current actor, remaining actions, movement and End turn in a stable panel. Show next actor beside it. Put infrequent commands in a toolbar with overflow, and let initiative and log share a collapsible dock. At a requested 1366 × 768 one offscreen configuration expanded combat to 2025 px wide. Check the native Windows result at 100%, 125% and 150% scaling. App/TestingMap.py 3756–3834, 3934, 3974.

**Visual direction.** Retain the dark theme and light option. Replace the four tall custom-painted tabs with compact text navigation. The Encounter Builder label clipped in the offscreen capture. Use bundled SVG icons with text for essential actions. Reserve the warm accent for the next action, use a neutral surface for secondary controls, and always pair difficulty color with text. Use consistent 8 px spacing increments and a clear focus outline. At 1280 × 720, require the party, first enemy, difficulty and primary action to be visible together without horizontal scrolling.

## Performance evidence

These are local experiments with temporary substitutions. No production optimizations were installed. Timings vary with machine, seed and encounter.

| Workload | Current | Prototype | Implementation |
|---|---:|---:|---|
| Spell radius 12 from cell 0, 27,255 cells | 7,291 ms | 8.4 ms | Iterate indices directly and keep the existing tree builder. Repeated list conversion and index searches are quadratic. All 127 returned indices matched. App/TestingMap.py 2172–2177. |
| Text zoom, 428 descendants | 1,104 ms | 15–17 ms | Recursive findChildren inside recursion made 337,644 visits. Apply once per widget or inherit a base font. Restore textScale on startup and unify wheel and keyboard zoom. App/main.py 1631–1649, 1669–1708. |
| Ten 4 vs 6 fights | 261 ms | 134 ms | Avoid inspecting the whole Python stack on every move. Pass the movement budget explicitly and validate before clearing the old footprint. Replace SystemExit with a rejected move. model/map.py 46–70. |
| Four heroes vs 100 Goblins, 21 rounds | 3.155 s | 0.733 s | Combine lighter caller lookup, skipping debug map string construction when logging is off, and reusing BFS distance fields. model/map.py 377–408, engine/combat.py 216, 240, engine/targeting.py 125. |

Spell measurements were single runs including tree construction. At grid settings 20 and 50 the same comparison was 10.8 vs 0.37 ms and 415 vs 1.74 ms. Zoom was measured offscreen with event processing and a one-pass font experiment. Combat runs used Python and NumPy seed 42 and the default 20-hex map. The small comparison used four Galleus actors versus six Goblins, seven paired batches after warmup, excluding loading and UI. All paired stats matched. The large comparison used Cobo, Adrel, Aldric and Galleus, three paired runs, with matching final-pair stats. Combat figures are medians. The experimental caller lookup is a measurement aid. Ship an explicit budget instead.

Bound the BFS cache by map, terrain revision and source cell. Invalidate on wall edits or map replacement. Cache only terrain distances that ignore occupants. Check full turn traces across multiple seeds, blocked corridors, large footprints and changing walls before enabling by default.

## Engineering sequence

**Keep PyQt5 for this work.** Introduce one draft object and one validated catalog behind the current widgets. Use Qt models for list rows and signals for updates. Move session transitions into the controller, with pure functions for validating rosters and resolving initiative. Break App/TestingMap.py into scene rendering, placement tools, turn controls and session persistence one behavior at a time.

Separate bundled defaults from user campaigns. Current stores write into the application tree and DMSim.spec bundles that tree. Use a writable user data location, versioned records, atomic replacements and recoverable backups. Keep portable scene references relative to the campaign. Replace serialized live object graphs with explicit session records and migration tests. Preserve existing saves during migration. Remove the simulation module's global map before concurrent runs.

**Release checks.** First add regression tests from the priority table. Then run the same scripted task at laptop size with both themes. Finally observe several DMs doing it without coaching. Record time, scrolls, backtracking, accidental roster changes and any hidden information revealed. Suggested targets are a repeat encounter in under a minute, no required save or reselection before play, and identical state after resume.

## Coverage and limits

Three specialized agents and the lead exercised PyQt5 offscreen on Windows with Python 3.12.1. The lead inspected captures of all four main tabs and used Segoe UI for the laptop layout check. These observations do not measure human preference or native multi-monitor behavior. A packaged executable, physical player display and real table session remain untested.

The repository's standalone runners passed 8 movement, 4 corridor, 8 wall and 7 stress checks, including 203 stress encounters. The performance script and four root compatibility and multiclass scripts exited successfully. **One success exit is misleading.** test_multiclass.py prints an Extra Attack failure while expecting Fighter 5 / Wizard 3 from a record that currently loads as Bard 3. It also describes a Sorcerer 4 / Warlock 1 as single-class. Use isolated fixtures and assertions with failing exit codes before drawing rules conclusions. The local virtual environment lacked pytest, so the scripts were invoked directly.

The HTML concept's JavaScript syntax and sample estimate calculations were checked separately. Browser policy blocked local file navigation, so its visual rendering and browser interactions remain unverified.
