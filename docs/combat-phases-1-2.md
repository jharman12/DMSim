# Combat accuracy and special attacks

> This page records phases 1 and 2. See [Combat conditions and reactive abilities](combat-phases-3-4.md) for updated timing, reactions, movement and remaining limitations.

## Playing an encounter

Start a new encounter to load updated monster definitions. In manual control, open **Special attacks** in the action dropdown. Point at a creature for a single attack, aim a cone in its direction, or choose the center of a sphere. Emanations originate at the acting creature. The resource panel shows remaining uses and recharge status. Hover over a weapon to see its mixed attack sequence. For example, selecting the Abomination's Cleaver executes Cleaver, Cleaver and Crush.

Both encounter modes enter turns through `engine.combat.begin_turn` and resolve choices through `engine.combat.doAction`. The AI scores possible targets. Manual control selects the aim on the map. Both paths recalculate who is in the area on resolution, count each creature once per impact, and apply the same saves and defenses. An unavailable action cannot be spent again by replaying its selection. New trials reset charges. Saved turns retain the selected aim and resources.

The catalog contains 293 records, including 47 flagged user creations. All 260 previously playable entries still load. Recovering 17 missing weapon lists brings the playable count to 277. The other 16 remain in the repair filter, including 13 incomplete entries and three creatures with no ordinary attack in the source. The original stat block is a reference, not a list of automated actions.

## Catalog conventions

The new fields are optional. The editor preserves unedited fields. Change the first weapon damage type in either editor. Characters can mark weapons as standard, magical, silvered or adamantine. Existing character weapons with recognized names get a default damage type. Unrecognized names stay untyped until specified. Use the JSON catalog for custom ability definitions.

| Field | Meaning |
|---|---|
| `damageTypes` | One damage type per weapon dice group. A spell may also specify one per dice expression. The weapon modifier is added once. |
| `damageResistances`, `damageImmunities`, `damageVulnerabilities` | Lists of damage types such as `["Cold", "Fire"]`. Like types are combined before rounding. |
| `physicalDefense` | Weapon-only resistance or immunity with a list of applicable physical types and a material that bypasses it. Magical weapons also bypass these nonmagical defenses. |
| `conditionImmunities` | Conditions blocked when applied. |
| `saveBonuses` | Total saving throw bonuses by full ability name, including proficiency. Explicit totals take precedence. |
| `saveProficiencies` | Proficient abilities. A character defaults to its starting class, or the first class listed in older saves. |
| `magicResistance` | Advantage on spell saves and actions marked magical. Legendary Resistance changes a failed save to a success immediately and spends a use. |
| `attackSequences` | The key is the weapon shown in the dropdown and the value is the ordered list of strikes. Legacy `multiAttack` counts remain the fallback. |
| `onHit` | Optional weapon effect. Examples include Wyvern poison, Saurfang's first hit, vampire drain, VanCleef's wound and Dark Reckoning's delayed burst. |
| `specialActions` | A list of actions. Supported shapes are `single`, `cone`, `sphere` and `emanation`. Distances are feet. |
| `uses`, `recharge`, `shared` | Encounter budget, minimum d6 result at turn start, and another action's resource name. Silver dragon breath choices share one recharge. |

Example special action from the imported catalog

```json
{
  "name": "Magma Breath",
  "shape": "cone",
  "radius": 90,
  "save": "Dexterity",
  "dc": 23,
  "damage": [["10d6", "Fire"], ["10d6", "Bludgeoning"]],
  "half": true,
  "recharge": 5
}
```

## Scope and approximations

- The update adds 42 special action definitions across 37 monsters, 39 mixed attack sequences and 29 weapon hit effects. Other monsters benefit from shared rules and updated data. The 47 imported records retain their original text and user flags.
- Built-in data corrections use the local SRD. The old importer interleaved scores and modifiers. For 233 matching records the first three scores matched the alternating fields. All six scores were restored from those stat blocks. Matching attack entries with placeholder dice or ranges were updated where the attack name and attack bonus matched. Unresolved legacy weapons can still have placeholder values.
- A recharge attack starts ready. A daily limit is treated as an encounter budget. Legendary Resistance currently spends on the first eligible failed save. The AI estimates immediate damage and control, without tactical resource conservation.
- Conditions from new attacks generally last through the victim's next turn. Restraint prevents movement, prone or slowed reduces movement, and some conditions impose disadvantage or skip a turn. This is a simplified model. It does not fully simulate grapples, escape checks, forced movement, exhaustion, petrification progression or exact source-relative durations.
- Repeated areas use the selected point. Choking Gas Bombs chooses nearby additional points automatically. Follow-up weapon attacks use eligible targets in reach. The AI plans special attacks from its current position. Visibility, hearing and vertical movement remain approximations.
- Special reactions and bonus actions, linked encounters, boss phase changes, destructible objects, summons and evolving terrain remain manual. A configured attack can still have manual secondary effects, such as the zombie created by Decimate. The app does not overwrite existing installed campaign data or retrofit saved actors already in combat.

## Verification

From the worktree root, run `python -m unittest discover -s tests -v` using the app's Python environment. The tests exercise fixed rolls, both action paths, area deduplication, all configured special attacks, shared charges, equipment exceptions, restored turns and the Qt map.

## Source attribution

This work includes material taken from the System Reference Document 5.1 (“SRD 5.1”) by Wizards of the Coast LLC and available at https://dnd.wizards.com/resources/systems-reference-document. The SRD 5.1 is licensed under the Creative Commons Attribution 4.0 International License available at https://creativecommons.org/licenses/by/4.0/legalcode.
