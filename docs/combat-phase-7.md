# Phase 7 · Encounter environments

## Preparing a map

Open **Environment** before starting combat. Choose **Lighting** and set **Allow flight** and **Enemies in their lair**. Neutral maps start in bright light with flight enabled and lair bonuses off. Bright light alone does not count as sunlight.

Select a terrain or lighting brush in **Environment**. Click or drag across the map to paint. Right-click to clear all effects from a hex. Press **Esc** or choose **Stop painting** to return to repositioning creatures. A hex can have one ground type and one lighting override, plus smoke and silence. Hover to see the layers.

Use **File → Simulate prepared map** to run trials with the current environment. Quick estimates use a neutral map. Layouts keep the environment and starting positions. Session saves keep the active effects, spent resources and painted hexes. Loading a layout without environment settings uses the defaults. Start a new encounter for updated catalog traits.

## What changes in combat

| Setting | Shared behavior |
| --- | --- |
| Sunlight and shade | Sun-sensitive creatures roll attacks and escape checks with disadvantage. Exposed vampires take radiant damage at turn start. Shade provides dim light. |
| Dim light and darkness | Shadow Stealth is available in dim light or darkness. Darkness limits ordinary sight. Darkvision has a range. Truesight and blindsight can penetrate Veil of Darkness. |
| Smoke and silence | Smoke obstructs sight along a ray. Blindsight can work through smoke. Silence and deafness affect hearing-dependent abilities such as Banshee Wail and echolocation. |
| Running water | Swimmers use their swim speed. Others pay extra movement unless flying. Configured vampires take acid damage at turn end. Running water and sunlight prevent Shadow Escape. |
| Climb and difficult ground | Climb uses climb speed where available. Walking up a climb or across difficult ground costs double. |
| Loose earth | Burrowers and flyers can cross these hexes. Solid walls remain impassable. |
| Flight | When allowed, flyers can use flight speed and avoid configured ground hazards. Disable flight for low ceilings. |
| Lair | Eligible enemies such as Vampire Umbral Lord gain one extra Legendary Resistance per encounter and one extra legendary action per turn cycle. |

Movement options, actual moves and automatic turns use the same route costs. A creature uses a single budget based on its fastest available speed. A slower mode spends proportionally more of that budget. Onyxia’s molten ground costs extra movement and can ignite a creature that ends its turn there. Burning deals 1d4 fire damage at turn start until extinguished with an action or running water.

## Scope and assumptions

- [Environment rules](../engine/environment.py) use optional `environmentTraits` on actor records. A creature without special senses uses normal sight. Player-facing fog is separate from combat visibility.
- The map stays two-dimensional. Flight, climbing and burrowing change movement and ground exposure. The engine does not track elevation, falls, submerged depth or tunneling through solid walls. Water painted under a token counts as contact for vampire weaknesses. Ground zones check voluntary movement at its destination.
- Sight uses hex centers. Walls can block attack rolls. Darkness affects attack advantage, opportunity attacks, counterspells, teleport destinations and actions marked as requiring sight. Area effects do not model full or partial cover around every obstacle. Silence affects hearing, without inferring spell components absent from the spell catalog.
- Shadow Stealth lasts until the creature attacks or its next turn. The token remains visible. Headlamps aim toward the nearest opponent. Shadow Escape removes the vampire from combat and logs its retreat. Resting places, resurrection and other between-encounter events stay with the DM.
- For regression coverage see [environment tests](../tests/test_environment.py) and [map session tests](../tests/test_session_restore.py). Run `python -m unittest discover -s tests -v` in the app environment.
