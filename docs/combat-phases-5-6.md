# Boss mechanics, summons and battlefield effects

> See [Phase 7 · Encounter environments](combat-phase-7.md) for updated terrain costs, burning, visibility and vampire weaknesses.

Start a new encounter from the updated catalog. Old saves retain their saved actors and abilities. This change does not overwrite an installed campaign or change its user-generated flags.

## Playing the encounter

- Hover over a token to see Mana Shield HP, the current boss phase, Invocation of Blood or a bomb’s height. Select a main or bonus action as usual. For a placement action such as Spawn Volatile Ooze, click an empty hex in range. Invalid placements do not consume the action.
- Attack a web, bone spike or ice tomb to free its prisoner. The object appears on a nearby legal footprint. An Ice Tomb also stuns its prisoner and blocks outside attacks. Use Break Free against a Giant Spider’s web or Scrape Off Slime after Rotface’s spray.
- Kinetic Bomb starts at 20 feet, drops 10 feet at the start of Valanar’s turn and rises 5 feet per hit. It bursts on reaching the ground. The map represents height with a number on a ground token.
- Mutated Slime, Ooze Flood, Veil of Darkness and molten ground use colored zones. Overlapping areas with the same name trigger at most once per actor per turn. Mutated Slime grows to a 30-foot radius. Ooze Flood starts along the nearest wall or map edge.
- Use Create Specter near a fallen humanoid as a Wraith. Plague-Dog can raise humanoids killed by Decimate. Mutated Infection can create a Plagueworks Ooze when its victim recovers. An adjacent ooze can use Merge if the enlarged footprint fits. The other ooze keeps its initiative position.

## Timing and data

[Encounter rules](../engine/lifecycle.py) handle start and end effects, damage absorption and zero HP. The catalog’s optional `encounterRules` field describes each creature’s passives. Both modes use these rules for healing suppression, bravery, Marshal Undead, damage auras, death bursts, contact damage, regeneration, Relentless and Undead Fortitude.

Lady Deathwhisper starts with 150 Mana Shield HP. Defenses apply before the shield. Only overflow reaches HP and triggers a concentration save. Shadow Bolt gives way to Frostbolt and Paralyzing Touch when the shield breaks. Deathly Teleport then becomes eligible.

Putricide changes from Phase 1 to Phase 2 on the same initiative entry. The second phase restores 299 HP and legendary resistances, and replaces the first phase’s attack list. Choking Gas Bombs and Malleable Goo share a recharge. Volatile Ooze and Gas Cloud each lock after use. Destroying one unlocks the other.

A council of at least two princes starts with Valanar empowered when present. At the end of his turn a d6 selects a prince. The empowered prince takes double damage and gains one legendary use. A standalone prince does not receive this encounter-specific vulnerability.

[Battlefield rules](../engine/battlefield.py) maintain objects, summons, linked conditions and hazards on the map. The loader copies referenced templates from the active catalog. The original records remain separate from live state. Creatures enter initiative after their owner. If that slot has passed, they wait until the next round. Objects never receive their own turns or keep a defeated side in combat. The manual map and automated trials use the same placement checks, effects and cleanup.

## Model limits

- An effect that cannot fit its object or summon on the board logs the failed placement. The map does not model vertical occupancy, exact line of sight or suffocation. For Ice Tombs, the player selects the first target and the engine chooses a second eligible target.
- Sneed uses the existing Goblin record because the catalog has no Goblin Boss. Create Specter uses a nearby humanoid death recorded in the current fight. Linked templates must be present in the campaign catalog.
- Voluntary movement checks the destination. Forced movement checks each step. Molten ground deals 1d4 fire damage at turn end as a simplified burning effect. Terrain costs, enduring fire, armor and weapon corrosion, and sunlight or running-water rules remain manual. Ground zones end when their source dies.
- The AI uses automatic priorities and nearest legal placements. These rules cover configured combat effects, not every option in a stat block.

## Verification

Run `python -m unittest discover -s tests -v` with the app environment. See [fixed-roll scenarios](../tests/test_encounter_rules.py) and [Qt session tests](../tests/test_session_restore.py) for examples.
