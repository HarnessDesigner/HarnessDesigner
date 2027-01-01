# © 2025-2026 Kevin G. Schlosser

"""
Read a bundle section into the hand-editing model, check it and write it back.

A section is a bundle: the branches of a transition show the cable of the bundle
attached to them. GUI thread only.

A multi-conductor cable that runs through a bundle is one member of its section,
like a wire: its row id sits in the layers and ``wires`` holds its row.
:func:`add_cable` and :func:`remove_cable` put one in a bundle and take it out.
"""

from typing import TYPE_CHECKING, Any
import dataclasses
import operator

from ..concentric import edit as _edit
from ..concentric import rules as _rules
from . import concentric_handler as _concentric_handler
from . import wire_routing_handler as _wire_routing_handler
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..database import project_db as _project_db
    from ..database.project_db import pjt_bundle as _pjt_bundle
    from ..database.project_db import pjt_cable as _pjt_cable


__all__ = ['Section', 'load', 'faults', 'save', 'prepare_repack', 'add_cable', 'remove_cable', 'end_text',
           'cable_end_text']


@dataclasses.dataclass
class Section:
    """
    One bundle and the cable inside it.

    Attributes:

    * bundle: The bundle.
    * concentric: Its cable, None while nothing has been laid out.
    * wires: Every wire and cable of the section, placed or not, by id.
    * diameters: Outer diameter of each of them that has one in the catalog.
    * states: The layers, core first.
    * unplaced: Wires that run through the bundle but are in no layer.
    * no_diameter: Wires the catalog gives no outer diameter for.
    * strays: Wires in a layer that are no longer routed through the bundle.
    * routed: Wires whose route names this bundle, and its cables, so they stay
      known to the section when they are in no layer.
    * cables: Which ids of ``wires`` are cables.
    """

    bundle: Any
    concentric: Any
    wires: dict[bytes, Any]
    diameters: dict[bytes, float]
    states: list[_edit.LayerState]
    unplaced: list[bytes]
    no_diameter: list[bytes]
    strays: list[bytes]
    routed: set[bytes]
    cables: set[bytes]


@_check_types.do
def _layers(concentric: Any) -> list[Any]:
    """
    The layer rows of a cable, core first.

    :param concentric: The cable.
    :type concentric:  :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: The rows.
    :rtype: list
    """

    return sorted(concentric.layers, key=operator.attrgetter('idx'))


@_check_types.do
def _states(concentric: Any, wires: dict[bytes, Any], diameters: dict[bytes, float]) -> list[_edit.LayerState]:
    """
    Read the layers of a cable.

    :param concentric: The cable.
    :type concentric:  :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :param wires: Receives every wire found in a layer.
    :type wires:  dict

    :param diameters: Receives the diameter of each of them that has one.
    :type diameters:  dict

    :returns: The layers, core first.
    :rtype: list[:class:`~harness_designer.concentric.edit.LayerState`]
    """

    # a cable that was never solved has every wire on the same spot, so no place says anything about gaps
    unsolved = _concentric_handler.needs_plan(concentric)
    states = []

    for index, layer in enumerate(_layers(concentric)):
        rows = []

        for row in sorted(layer.members, key=operator.attrgetter('idx')):
            wire = row.member
            wires[wire.db_id] = wire
            diameter = float(wire.part.od_mm or 0.0)

            if diameter > 0.0:
                diameters[wire.db_id] = diameter
                rows.append(row)

        state = _edit.LayerState(fillers=int(layer.num_fillers or 0), direction=layer.lay_direction,
                                 lay_ratio=float(layer.lay_ratio or 0.0) or _rules.LAY_RATIO_DEFAULT)
        biggest = max((diameters[row.member_id] for row in rows), default=0.0)

        for row in rows:
            point = row.position2d

            if not unsolved and _edit.is_gap_wire(diameters[row.member_id], biggest, point.x, point.y,
                                                  float(layer.diameter or 0.0), not index):
                state.gaps.append(row.member_id)
            else:
                state.wires.append(row.member_id)

        if not index or state.wires or state.gaps or state.fillers:
            states.append(state)

    for index, state in enumerate(states):
        if not state.direction:
            state.direction = _rules.lay_direction(len(states) - 1 - index)

    if len(states) == 1 and not (states[0].wires or states[0].gaps):
        states = []

    return states


@_check_types.do
def load(bundle: "_pjt_bundle.PJTBundle") -> Section:
    """
    Read a bundle section.

    :param bundle: The bundle.
    :type bundle:  :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The section.
    :rtype: :class:`Section`
    """

    concentric = _concentric_handler.find_concentric_for_bundle(bundle)
    wires: dict[bytes, Any] = {}
    diameters: dict[bytes, float] = {}
    states = []

    if concentric is not None:
        states = _states(concentric, wires, diameters)

    placed = set(wires)
    through = {wire.db_id: wire for wire in bundle.wires}
    cables = {cable.db_id: cable for cable in bundle.cables}
    through.update(cables)
    routed = set(bundle.table.db.pjt_wire_paths_table.wire_ids_for_bundle(bundle.db_id))
    routed.update(cables)

    for wire_id, wire in through.items():
        wires[wire_id] = wire
        diameter = float(wire.part.od_mm or 0.0)

        if diameter > 0.0:
            diameters[wire_id] = diameter

    return Section(
        bundle, concentric, wires, diameters, states,
        unplaced=[wire_id for wire_id in through if wire_id not in placed and wire_id in diameters],
        no_diameter=[wire_id for wire_id in wires if wire_id not in diameters],
        strays=[wire_id for wire_id in placed if wire_id not in through],
        routed=routed,
        cables=set(cables))


@_check_types.do
def faults(section: Section) -> list[_edit.Fault]:
    """
    Check a section: its layers, its wires and its cover.

    :param section: The section.
    :type section:  :class:`Section`

    :returns: What is wrong; empty when nothing is.
    :rtype: list[:class:`~harness_designer.concentric.edit.Fault`]
    """

    found = _edit.find_faults(section.states, section.diameters)

    if section.unplaced:
        found.append(_edit.Fault(None, _edit.ERROR, f'{len(section.unplaced)} wire(s) or cable(s) run through this '
                                                    f'section but are in no layer.', tuple(section.unplaced)))

    if section.no_diameter:
        found.append(_edit.Fault(None, _edit.ERROR, f'{len(section.no_diameter)} wire(s) have no outer diameter in the '
                                                    f'catalog, so they cannot be laid out.', tuple(section.no_diameter)))

    if section.strays:
        found.append(_edit.Fault(None, _edit.WARNING, f'{len(section.strays)} wire(s) are in a layer but no longer routed '
                                                      f'through this bundle.', tuple(section.strays)))

    if section.states:
        outer = _edit.measure(section.states, section.diameters)[-1].end_diameter
        part = section.bundle.part

        if outer > part.max_dia + 1e-6:
            found.append(_edit.Fault(None, _edit.ERROR, f'The cover is too small: the wires make {outer:.2f} mm and this '
                                                        f'cover takes at most {part.max_dia:.2f} mm.'))
        elif outer < part.min_dia - 1e-6:
            found.append(_edit.Fault(None, _edit.WARNING, f'The cover is loose: the wires make {outer:.2f} mm and this '
                                                          f'cover is made for {part.min_dia:.2f} mm or more.'))

    return found


@_check_types.do
def save(ptables: "_project_db.PJTTables", section: Section) -> None:
    """
    Write the layers of a section to the project.

    Empty rings are dropped. Every wire's place is worked out again from the
    layers. A wire in no layer loses its row; a cable keeps its row, which is
    what says it is in the bundle, with no layer.

    :param ptables: The project tables.
    :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

    :param section: The section.
    :type section:  :class:`Section`
    """

    states = [state for index, state in enumerate(section.states)
              if not index or state.wires or state.gaps or state.fillers]

    if len(states) == 1 and not (states[0].wires or states[0].gaps):
        states = []

    section.states = states

    if section.concentric is None:
        section.concentric = _concentric_handler.concentric_for_bundle(ptables, section.bundle)

    concentric = section.concentric
    existing = _layers(concentric)
    rows = {row.member_id: row for layer in existing for row in layer.members}
    bundle_cables = ptables.pjt_bundle_cables_table.for_bundle(section.bundle.db_id)
    rows.update({row.cable_id: row for row in bundle_cables})
    layers = existing[:len(states)]

    for index in range(len(layers), len(states)):
        layers.append(ptables.pjt_concentric_layers_table.insert(index, 0, 0, concentric.db_id, 0.0))

    infos = _edit.measure(states, section.diameters)
    places = {}

    if states:
        places = _edit.places(states, section.diameters)[0]

    for index, (state, info, layer) in enumerate(zip(states, infos, layers)):
        placed = state.wires + state.gaps

        for number, wire_id in enumerate(placed):
            x, y = places[wire_id]
            row = rows.pop(wire_id, None)

            if row is None:
                point = ptables.pjt_points2d_table.insert(x, y, 0.0)
                ptables.pjt_concentric_wires_table.insert(
                    layer.db_id, number, wire_id, point.db_id, bool(section.wires[wire_id].is_filler_wire))
                continue

            row.layer_id = layer.db_id
            row.idx = number
            point = row.position2d

            with point:
                point.x = x
                point.y = y

            point._process_callbacks()  # NOQA

        layer.idx = index
        layer.num_wires = len(placed)
        layer.num_fillers = state.fillers
        layer.diameter = info.end_diameter
        layer.lay_ratio = state.lay_ratio
        layer.lay_length = info.lay_length
        layer.lay_direction = state.direction

    for row in rows.values():
        if row.is_cable:
            row.layer_id = None
        else:
            row.delete()

    for layer in existing[len(states):]:
        layer.delete()


@_check_types.do
def prepare_repack(ptables: "_project_db.PJTTables", section: Section) -> Any:
    """
    Make a section's cable hold exactly the section's wires and cables, ready to be solved.

    Creates the cable if there is none, takes out the wires that no longer run
    through the bundle and adds the wires and cables that are in no layer.

    :param ptables: The project tables.
    :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

    :param section: The section.
    :type section:  :class:`Section`

    :returns: The cable.
    :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`
    """

    concentric = _concentric_handler.concentric_for_bundle(ptables, section.bundle)

    for layer in concentric.layers:
        for row in layer.wires:
            if row.wire_id in section.strays:
                row.delete()

    for wire_id in section.unplaced:
        if wire_id not in section.cables:
            _concentric_handler.add_wire(ptables, concentric, section.wires[wire_id])

    unplaced_cables = [wire_id for wire_id in section.unplaced if wire_id in section.cables]

    if unplaced_cables:
        layers = _layers(concentric)

        if not layers:
            layers = [ptables.pjt_concentric_layers_table.insert(0, 0, 0, concentric.db_id, 0.0)]

        outer = layers[-1]

        for cable_id in unplaced_cables:
            row = ptables.pjt_bundle_cables_table.find(section.bundle.db_id, cable_id)
            row.idx = len(outer.members)
            row.layer_id = outer.db_id

        outer.num_wires = len(outer.members)

    return concentric


@_check_types.do
def add_cable(ptables: "_project_db.PJTTables", bundle: "_pjt_bundle.PJTBundle", cable: "_pjt_cable.PJTCable") -> bool:
    """
    Put a cable in a bundle.

    Where the bundle already has a layout the cable goes in its outermost layer,
    which is then measured again; re-packing sorts out where it really belongs.

    :param ptables: The project tables.
    :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

    :param bundle: The bundle.
    :type bundle:  :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param cable: The cable.
    :type cable:  :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: False if the cable is in the bundle already.
    :rtype: bool
    """

    table = ptables.pjt_bundle_cables_table

    if table.find(bundle.db_id, cable.db_id) is not None:
        return False

    point = ptables.pjt_points2d_table.insert(0.0, 0.0, 0.0)
    table.insert(bundle.db_id, cable.db_id, point.db_id)

    section = load(bundle)

    if section.states and cable.db_id in section.unplaced:
        section.states[-1].wires.append(cable.db_id)
        save(ptables, section)

    return True


@_check_types.do
def remove_cable(ptables: "_project_db.PJTTables", bundle: "_pjt_bundle.PJTBundle", cable_id: bytes) -> set:
    """
    Take a cable out of a bundle. The cable itself stays.

    A cable routed through the bundle also leaves every other bundle of the same run
    (``wire_routing_handler.unroute_from_bundle``).

    :param ptables: The project tables.
    :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

    :param bundle: The bundle.
    :type bundle:  :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param cable_id: The cable.
    :type cable_id:  bytes

    :returns: The ids of the bundles the cable left.
    :rtype: set
    """

    cable = ptables.pjt_cables_table[cable_id]
    left = {bundle.db_id}

    for view in ('3d', 'pegboard'):
        left |= _wire_routing_handler.unroute_from_bundle(ptables, cable, bundle.db_id, view)

    for bundle_id in left:
        row = ptables.pjt_bundle_cables_table.find(bundle_id, cable_id)

        if row is None:
            continue

        was_placed = row.layer_id is not None
        row.delete()

        if was_placed:
            save(ptables, load(ptables.pjt_bundles_table[bundle_id]))

    return left


@_check_types.do
def cable_end_text(ptables: "_project_db.PJTTables", cable: "_pjt_cable.PJTCable", start: bool) -> str:
    """
    Name what one end of a cable goes to: what its conductors are attached to there.

    Where the end is split a conductor's lead runs from its split point to what it
    is attached to; where it is not, the conductor's own end point is.

    :param ptables: The project tables.
    :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

    :param cable: The cable.
    :type cable:  :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :param start: True for the start end.
    :type start:  bool

    :returns: The names, each once, separated by commas; ``''`` for an open end.
    :rtype: str
    """

    names = []

    for conductor in cable.conductors:
        if start:
            split_point = conductor.start_split_point3d_id
            point_id = conductor.start_position3d_id
        else:
            split_point = conductor.stop_split_point3d_id
            point_id = conductor.stop_position3d_id

        if split_point is not None:
            for wire in ptables.pjt_wires_table.leads_of(conductor.db_id):
                if wire.stop_position3d_id == split_point:
                    point_id = wire.start_position3d_id

        name = end_text(ptables, point_id)

        if name and name not in names:
            names.append(name)

    return ', '.join(names)


@_check_types.do
def end_text(ptables: "_project_db.PJTTables", point_id: bytes | None) -> str:
    """
    Name what a wire end is attached to, looking past any service loops.

    :param ptables: The project tables.
    :type ptables:  :class:`~harness_designer.database.project_db.PJTTables`

    :param point_id: The 3D point of the wire end.
    :type point_id:  bytes | None

    :returns: ``'housing : cavity'``, a terminal or splice name, or ``''`` for an
              open end.
    :rtype: str
    """

    if point_id is None:
        return ''

    point_id = ptables.pjt_wires_table.point_past_loops(point_id)
    found = ptables.pjt_terminals_table.select('id', attach_point3d_id=point_id)

    if found:
        terminal = ptables.pjt_terminals_table[found[0][0]]
        cavity = terminal.cavity

        if cavity is None:
            return terminal.name

        return f'{cavity.housing.name} : {cavity.name}'

    for column in ('branch_point3d_id', 'start_point3d_id', 'stop_point3d_id'):
        found = ptables.pjt_splices_table.select('id', **{column: point_id})

        if found:
            return ptables.pjt_splices_table[found[0][0]].name

    return ''
