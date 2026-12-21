"""Layout files and detached session snapshots for the combat workspace."""
import copy
import json
from itertools import chain
from pathlib import Path

from PyQt5.QtGui import QColor

from app_paths import atomic_write
from engine.size_utils import (
    compute_footprint, get_actor_anchor, get_actor_anchor_index, get_size_cat,
)


def layout_key(enc, default_map):
    return [Path(enc.mapImage or default_map).name,
            int(enc.numHexes), len(enc.map._coord_list)]


def layout_data(grid, key, fog_indices):
    """Store terrain and starting slots without combatant statistics."""
    return {
        'version': 1,
        'map': key,
        'fog': sorted(fog_indices),
        'walls': [[grid._coord_idx[c], grid.wall_data.get(c, {})] for c in sorted(grid.walls)],
        'slots': {
            side: {a.name: get_actor_anchor_index(a, grid) for a in getattr(grid, side)}
            for side in ('party', 'enemy')
        },
    }


def save_layout(path, data):
    atomic_write(Path(path), json.dumps(data, indent=2).encode())


def load_layout(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def apply_layout(state, data, key):
    """Stage placement on a detached snapshot. Never mutate the live roster."""
    if data['version'] != 1 or data['map'] != key:
        raise ValueError("Open the same map with the same grid size as the saved layout.")
    grid = state['encounter'].map
    coords = grid._coord_list

    def checked(i):
        if type(i) is not int or not 0 <= i < len(coords):
            raise ValueError("A saved hex is outside this grid.")
        return i

    state['fog_indices'] = {checked(i) for i in data['fog']}
    grid.wall_data = {}
    for i, wall in data['walls']:
        if (not isinstance(wall, dict)
                or not isinstance(wall.get('color', ''), str)
                or not QColor(wall.get('color', '#707070')).isValid()
                or type(wall.get('destructible', False)) is not bool
                or any(wall.get(k) is not None and type(wall[k]) is not int for k in ('hp', 'ac'))):
            raise ValueError("Invalid wall properties.")
        grid.wall_data[coords[checked(i)]] = wall
    grid.walls = set(grid.wall_data)
    blocked = set(grid.walls)
    assignments = []
    for side in ('party', 'enemy'):
        slots = {name: coords[checked(i)] for name, i in data['slots'][side].items()}
        actors = getattr(grid, side)
        # Reserve matching names before assigning remaining slots to new actors.
        for actor in sorted(actors, key=lambda a: a.name not in slots):
            preferred = slots.pop(actor.name, None)
            if preferred is None and slots:
                preferred = slots.pop(next(iter(slots)))
            assignments.append((actor, preferred, get_actor_anchor(actor, grid)))

    grid.arrayCenters = dict.fromkeys(coords, '')
    for actor, preferred, original in assignments:
        size = get_size_cat(actor)
        for anchor in chain((preferred, original), coords):
            if anchor is None or anchor in blocked:
                continue
            footprint = compute_footprint(anchor, size, grid)
            if blocked.isdisjoint(footprint):
                blocked.update(footprint)
                actor._anchor_coord = anchor
                for c in footprint:
                    grid.arrayCenters[c] = actor
                break
        else:
            raise ValueError(f"No free space for {actor.name}.")
    return state


def capture_session(window):
    """Copy gameplay data without detaching the running widget, even on failure."""
    enc = window.myEncounter
    memo = {id(ref): None for ref in (
        enc.graphicsViewer, enc.map.graphicsViewer, enc.map.combatLog
    ) if ref is not None}
    panel = window.turn_action_panel
    return copy.deepcopy({
        'save_version': 2,
        'encounter': enc,
        'turn_serial': window._turn_serial,
        'oldest_serial': window._oldest_serial,
        'encounter_started': not window.map_view._pre_encounter,
        'fog_indices': window.map_view._fog_indices,
        'manual_actors': window.controller.manual_actors,
        'turn_records': window._turn_records,
        'choices': window.turnChoices,
        'choice': window.turnChoice,
        'bonus_choice': window._bonus_choice,
        'turn_page': panel.pages.currentIndex(),
        'bonus_target_label': panel.bonus_targets_label.text(),
        'target_label': panel.targets_label.text(),
        'attack_slots': panel.attack_targets.slots,
        'attack_active': panel.attack_targets.active,
        'action_name': panel.action_dropdown.currentText(),
        'bonus_name': panel.bonus_action_dropdown.currentText(),
    }, memo)
