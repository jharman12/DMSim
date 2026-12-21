"""DM-only map readouts. Nothing here is added to the shared graphics scene."""
from PyQt5.QtCore import Qt, QRectF
from PyQt5.QtGui import QColor, QPen
from engine.size_utils import get_actor_anchor_index
from engine.targeting import _bfs_cost_from


def conditions(actor):
    labels = sorted(getattr(actor, 'active_conditions', ()) or ())
    labels.extend(str(s) for s in getattr(actor, 'status', ()) or ())
    if getattr(actor, 'restrained', None):
        labels.append('Restrained')
    if getattr(actor, 'cc', None):
        labels.append('Incapacitated')
    if getattr(actor, 'concentration_spell', None):
        labels.append('Concentrating')
    return ', '.join(dict.fromkeys(labels))


def hover_text(view, index):
    grid, actor = view.encounter.map, view.curActor
    if not 0 <= index < len(grid._coord_list):
        return ''
    coord = grid._coord_list[index]
    occupant = grid.arrayCenters[coord]
    parts = []
    for owner in getattr(grid, 'party', []) + getattr(grid, 'enemy', []):
        totem = getattr(owner, 'totem', None)
        if totem and totem.coord == coord:
            parts.extend([f"{owner.name} · {totem.name}", f"AC {totem.ac} · {totem.health} HP",
                          f"{totem.remaining} pulses left"])
    if occupant:
        parts.extend([occupant.name, f'{max(0, occupant.health)}/{occupant.maxHealth} HP',
                      conditions(occupant)])
    if view._pre_encounter:
        return '  ·  '.join(filter(None, parts))
    origin = get_actor_anchor_index(actor, grid)
    if origin is None:
        return ''
    if view.spellAreaCheck:
        # Use the preview position as the caster may have dragged before casting.
        preview = view.getCurActorHexIndex()
        if preview is not None:
            origin = preview
    distance = grid.distanceCalc(origin, index)
    parts.append(f'{distance * 5:g} ft away')
    if view.spellAreaCheck:
        if view.spellAreaType == 'single':
            if index not in view.spell_index:
                parts.append('Out of range')
            elif getattr(view, 'feature_name', None):
                from engine.features import legal_target
                parts.append('Valid target' if legal_target(actor, grid, view.feature_name, coord)
                             else 'Invalid target')
            elif occupant and occupant is not actor:
                parts.append('Valid target')
            else:
                parts.append('Choose another creature')
        elif view.spellRange is not None and distance > view.spellRange:
            parts.append('Beyond cast range')
        elif view.spellAreaType:
            parts.append('Aim area')
    elif coord in grid.walls:
        parts.append('Wall')
    elif not occupant:
        cost = _bfs_cost_from(origin, grid).get(index)
        if cost is None:
            parts.append('No route')
        elif index not in (view.curMoveCoords or ()):
            parts.append(f'Path {cost * 5} ft · Cannot move here')
        elif cost * 5 > actor.speed:
            parts.append(f'Dash {cost * 5} ft')
        else:
            parts.append(f'Move {cost * 5} ft · {actor.speed - cost * 5:g} ft left')
    return '  ·  '.join(filter(None, parts))


def paint_tokens(view, painter, scene_rect):
    """Paint exclusively on the DM viewport, with badges sized in screen pixels."""
    if not view.character_objs:
        return
    painter.save()
    transform = painter.worldTransform()
    painter.resetTransform()
    font = painter.font()
    font.setBold(True)
    font.setPixelSize(11)
    painter.setFont(font)
    in_range = set(view.spell_index) if view.spellAreaCheck and view.spellAreaType == 'single' else set()
    grid = getattr(view.encounter, 'map', None)
    targets = set()
    if in_range and grid:
        for i in in_range:
            if 0 <= i < len(grid._coord_list):
                occupant = grid.arrayCenters[grid._coord_list[i]]
                if occupant and occupant is not view.curActor:
                    targets.add(id(occupant))
    background = QColor('#111926')
    if grid:
        for owner in view.character_objs:
            totem = getattr(owner, 'totem', None)
            if totem and totem.coord in grid._coord_idx:
                center = transform.map(view.arrayCenters[grid._coord_idx[totem.coord]])
                badge = QRectF(center.x()-10, center.y()-10, 20, 20)
                painter.setBrush(background)
                painter.setPen(QPen(QColor('#ffd477'), 2))
                painter.drawRoundedRect(badge, 5, 5)
                painter.drawText(badge, Qt.AlignCenter, totem.name[0] + "T")
    for actor, item in zip(view.character_objs, view.character_items):
        scene_bounds = item.sceneBoundingRect()
        if not scene_rect.intersects(scene_bounds) or not item.isVisible():
            continue
        bounds = transform.mapRect(scene_bounds)
        center = bounds.center()
        w = bounds.width()
        if id(actor) in targets:
            painter.setPen(QPen(QColor('#72f6f2'), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(bounds.adjusted(1, 1, -1, -1))
        if w < 10:
            continue
        painter.setPen(Qt.NoPen)
        fraction = min(1., max(0., actor.health / max(1, actor.maxHealth)))
        length = min(w * .78, 60.)
        bar = QRectF(center.x() - length / 2, bounds.bottom() - 4, length, 4)
        painter.fillRect(bar, background)
        bar.adjust(1, 1, -1, -1)
        bar.setWidth(bar.width() * fraction)
        painter.fillRect(bar, QColor('#66dfaa' if fraction > .5 else '#ffc962' if fraction > .25 else '#ff6975'))
        if w < 17:
            continue
        number = actor.name.removeprefix(getattr(actor, 'catalog_name', actor.name)).strip()
        if number.isdigit():
            width = painter.fontMetrics().horizontalAdvance(number) + 6
            badge = QRectF(bounds.left(), bounds.top(), width, 14)
            painter.setBrush(background)
            painter.drawRoundedRect(badge, 4, 4)
            painter.setPen(QColor('#ffffff'))
            painter.drawText(badge, Qt.AlignCenter, number)
        if conditions(actor):
            painter.setPen(QPen(background, 1))
            painter.setBrush(QColor('#ffcb72'))
            size = min(11, w * .36)
            marker = QRectF(bounds.right() - size, bounds.top(), size, size)
            painter.drawEllipse(marker)
            if size >= 10:
                painter.drawText(marker, Qt.AlignCenter, '!')
    painter.restore()
