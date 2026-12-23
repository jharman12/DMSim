# Using DMSim at the table

## Prepare an encounter

1. Open **Encounters**. Pick **New**, **Open saved…** or **Recent**. Use **Duplicate** to keep a previous encounter intact when making a variant.
2. Choose **Use saved party…** to bring in characters from another encounter. Double-click its name. You can also create a character under **Characters** and choose **Save and add to party**. New sheets start as an editable level 1 Fighter with 10 HP, AC 10 and a longsword.
3. Find enemies by name and press Enter to add the selected quantity. Select a row and use **+1** or **−1** to adjust the group. **Monsters → Show only monsters needing repair** lists incomplete records and the fields that need attention.
4. Choose a map, import one, or keep the default. A higher grid density produces smaller hexes. **Open map** uses the visible draft even if you haven't saved it. An empty roster is fine for terrain preparation.
5. Drag tokens, mark walls and paint fog. Check **Player view** before showing the display to players. Use **Control** for manual actions and **Dice** for physical rolls.

## Run a turn

- **Turn Order** shows the current actor and up to five upcoming turns. Check **Turn Actions** for HP, remaining movement and spent actions. A ready bonus action means the resource is unspent. The **Bonus** tab opens when the actor has a bonus option.
- Choose a weapon under **Action**. Click a creature for each attack, including the same creature twice. **Same target** fills all attacks from the selected row or first assigned target. Click a row to change its target, use **×** to clear that row or **Clear targets** to start over. Choose **Resolve attacks** when ready.
- Switch between **Action** and **Bonus** to choose targets independently. **Slots** shows spell resources when available. **End Turn** advances initiative.
- Hover on the DM map to check targeting range or movement cost. Numbered badges distinguish creatures with similar names. The DM overlay stays off the player display.
- In **Game Log**, expand **Show rolls** to inspect the dice behind an outcome.

## Choose what to save

| Goal | Command | What comes back |
|---|---|---|
| Reuse a roster | Encounters → Save draft | Name, party, NPCs, enemies, image and grid density |
| Reuse terrain | Map → File → Save Layout | Walls, fog and starting slots. Load the layout before combat on the same map and density. Check positions after changing the roster. |
| Continue play | Map → File → Save Encounter | A .dmsave session including turn state, positions and spent actions. Choose Resume combat in Encounters. Only open trusted session files, which use Python pickle for legacy compatibility. |

The previous version of an overwritten campaign file is kept beside it with a .bak suffix. Copy that backup to a separate location before recovering it. The encounter library also offers Undo delete for the last deletion during this session. Keep a separate backup before upgrading an installed copy.

Source runs continue to use the existing project files. Packaged Windows builds initialize missing campaign files under %LOCALAPPDATA%\DMSim\Campaign from the bundled data. Existing files at that destination take precedence. If an older installation stores custom records under its own _internal folder, preserve that folder before replacing the installation.

## Estimate the fight

Use **Suggest count…** to preview enemy quantities for the available difficulty tiers. The calculation uses XP. Confirm a suggestion to apply it to the draft.

Choose **Trials** in the builder for both simulation modes. The default is 10 and the range is 1–1,000. **Simulate** in the builder runs on a neutral 20-hex grid with randomized starts. **File → Simulate prepared map** in the map window uses a detached copy of the current positions and terrain. Both options use automated combat. Trials reaching 200 rounds are reported as inconclusive and excluded from the displayed win rate. The estimate is a sample, and actual play depends on player decisions.

## Shortcuts

| Shortcut | Encounter builder | Map |
|---|---|---|
| Ctrl+S | Save draft | Save session |
| F5 | Open map | Begin combat when both sides are present |
| Ctrl+0 | Reset text size | Fit map |
| Ctrl+Z | Standard text undo in fields | Restore latest turn checkpoint |
| Ctrl+T | Switch theme | |

During play, use **View** to reopen hidden panels. Scroll over the map to zoom. **End Turn** stays visible while you scroll the actions panel.
