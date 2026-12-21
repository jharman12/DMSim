# Combat conditions and reactive abilities

> This page records phases 3 and 4. See [Boss mechanics, summons and battlefield effects](combat-phases-5-6.md) for the next set of changes and current limitations.

Start a new encounter to load the updated definitions. Existing encounters keep their saved actors. The user-generated flag still controls catalog filtering and removal. Both kinds of monster use the same rules.

## Taking a turn

Choose a main action and a bonus action independently. Use the bonus targeting button for a creature, an area or a movement destination. A rejected target leaves the bonus action available. For example, use the Abomination’s Cleaver sequence to grapple a creature with Crush, then target that creature with Consume Life. A grappled actor can choose **Break Free**. Moving either participant beyond reach or incapacitating the grappler releases the hold.

Parry, Counterattack, Redirect Attack, Jinx, defensive spells and other reactions trigger automatically. Ordinary movement can provoke a melee attack before leaving reach. Disengage and Flyby prevent that attack. The Damned can strike when an enemy arrives within reach. Forced pushes and pulls stop at obstructions and do not spend movement or provoke attacks.

Legendary monsters get one automatic response window after another creature’s turn, including a skipped turn. The engine tries eligible configured actions in order, then an in-range legendary weapon. A silver dragon’s Wing Attack costs two uses. Jaina can use Frost Nova and Ice Barrier once each before her next turn. Uses refresh at the start of the monster’s own turn. For special-action saves, Legendary Resistance prioritizes applicable conditions, forced movement, execution and damage of at least one eighth of maximum HP or enough to drop the target. Ordinary saves keep the first-failure policy. Escape checks do not spend resistance.

## Shared rules

- [Turn resolution](../engine/combat.py) and [condition handling](../engine/rules.py) run in manual combat, automated turns and trials. Reopening the menu does not recharge actions. Fresh encounters clear ongoing effects, temporary HP, spent reactions and drain.
- [Attack and movement rules](../engine/tactics.py) cancel advantage against disadvantage. Pack Tactics checks for an adjacent, capable ally. Blood Frenzy checks current HP. Prone targets are easier to hit up close and harder to hit at range. Standing costs half speed when movement is possible. Frightened creatures cannot approach the source voluntarily.
- [Special attacks](../engine/special.py) use the same targeting and save resolution for main, bonus and legendary actions. Conditions can end on the target’s turn, expire relative to the source, allow repeated saves or require escape. Rotface’s Mutated Infection deals acid damage each turn and blocks healing until recovery.
- [Monster data](../actors/savedObjs/monsters.json) uses optional `combatTraits`, `reactions`, `bonusActions` and `legendaryOptions` arrays. Save-based actions use `specialActions` with `timing` set to `action`, `bonus_action` or `legendary`. Weapon riders use `onHit`. A signed `push` is in feet, with negative values for pulls. The original stat block remains reference text.

## Limits

Reactions and legendary actions use automatic choices in both modes. Counterspell responds to spell actions, not every magical ability. Movement checks reach at departure and arrival, without simulating every intervening hex for voluntary moves. Leap and teleport use destination checks. The map does not model flight height, visibility or hearing. A grapple has one tracked escape source per victim. Some special effects use a simplified condition, such as losing a turn for the Umbral Lord’s Command. Shield from Protective Magic covers the triggering attack.

Some stat-block options still need the DM, including Hurl Foe, Maneuver, Hide, domination, the fire thaw on Ice Prison, destroying webs and bone spikes, and creating an ooze after Mutated Infection. Boss transitions, auras, summons and persistent terrain are separate mechanics. The catalog is not a complete rules transcription.

Run `python -m unittest discover -s tests -v` in the app environment. The fixed-roll tests compare automatic and interactive resolutions. Qt tests exercise bonus targeting, save and restore.
