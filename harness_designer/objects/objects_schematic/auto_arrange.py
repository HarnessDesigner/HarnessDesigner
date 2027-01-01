# © 2025-2026 Kevin G. Schlosser

"""Connectivity-weighted whole-project auto-arrange for the 2D
schematic editor.

Single entry point: :func:`auto_arrange`. Builds a graph of every
housing/splice weighted by how many wires connect each pair, runs a
bounded force-directed layout so heavily-wired pairs converge closer
together (never tighter than both objects' own footprints plus
clearance for however many wires will need to route between them),
snaps the result onto the routing grid and resolves any residual
overlap, picks each housing's best 0/90/180/270 orientation by actually
running the router against each candidate and comparing total routed
length, then re-routes every wire for real (see ``wire_routing/reroute.py``).

Repositions and re-rotates every housing/splice unconditionally --
this is a deliberate, user-triggered whole-project command.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...wire_routing import routing as _wire_routing
from ...wire_routing import reroute as _wire_reroute
from ... import config as _config
from ... import check_types as _check_types

if TYPE_CHECKING:
    from .. import project as _project
    from .. import housing as _housing_obj


Config = _config.Config.editor_schematic

_MAX_ITERATIONS = 500
_CONVERGENCE_EPS = 0.01  # mm total displacement -- below this, stop early
_K_ATTRACT = 0.05
_K_REPEL = 4000.0
_ROTATION_CANDIDATES = (0.0, 90.0, 180.0, 270.0)
_BEND_PENALTY_MM = 10.0  # mm, per-bend penalty added to a rotation candidate's score


@_check_types.do
def _footprint_half_extent(node) -> tuple[float, float]:
    """
    Get half the width and height of a node's footprint as it is now turned.

    A node's dimensions do not depend on where it is, for a housing or a splice,
    so this can be computed once up front, before the layout moves it.

    :param node: Graph node to measure.
    :type node: :class:`~harness_designer.objects.housing.Housing` |
                :class:`~harness_designer.objects.splice.Splice`

    :returns: ``(half_width, half_height)`` in mm, zeros when the node has no
              bounds.
    :rtype: tuple[float, float]
    """

    bounds = node.objschematic.get_bounds()
    if bounds is None:
        return 0.0, 0.0

    min_x, min_z, max_x, max_z = bounds
    return (max_x - min_x) / 2.0, (max_z - min_z) / 2.0


@_check_types.do
def _node_center(node) -> tuple[float, float]:
    """
    Get the center of a node's schematic bounds.

    :param node: Graph node to locate.
    :type node: :class:`~harness_designer.objects.housing.Housing` |
                :class:`~harness_designer.objects.splice.Splice`

    :returns: ``(x, z)`` in mm, zeros when the node has no bounds.
    :rtype: tuple[float, float]
    """

    bounds = node.objschematic.get_bounds()
    if bounds is None:
        return 0.0, 0.0

    min_x, min_z, max_x, max_z = bounds
    return (min_x + max_x) / 2.0, (min_z + max_z) / 2.0


@_check_types.do
def _node_housing(terminal) -> _Union["_housing_obj.Housing", None]:
    """
    Find the housing that owns a terminal.

    The housing is reached through the terminal's seated cavity
    (``PJTCavity.housing``): a terminal row has no ``housing_id`` of its own, only
    a ``cavity_id``.

    :param terminal: Terminal to resolve.
    :type terminal: :class:`~harness_designer.objects.terminal.Terminal`

    :returns: The owning housing, or None for a terminal that is not in one.
    :rtype: :class:`~harness_designer.objects.housing.Housing` | None
    """

    pjt_cavity = terminal.db_obj.cavity
    if pjt_cavity is None:
        return None

    pjt_housing = pjt_cavity.housing
    if pjt_housing is None:
        return None

    return pjt_housing.get_object()


@_check_types.do
def _edge_weights(project: "_project.Project") -> dict:
    """
    Count the wires connecting each pair of housings or splices.

    A wire ending at a terminal that is in no housing has nothing to weight on that
    end and is left out of the graph, as is a wire with both ends on the same node.
    Such wires are still routed in the final pass.

    :param project: Project whose schematic wires are counted.
    :type project: :class:`~harness_designer.objects.project.Project`

    :returns: ``{frozenset({node_a, node_b}): wire_count}``.
    :rtype: dict[frozenset, int]
    """

    from .. import terminal as _terminal
    from .. import splice as _splice
    from .. import wire as _wire

    weights = {}
    for wire in project.schematic_wires:
        if not wire.is_connected:
            continue

        ends = []
        for sibling in (wire.start_sibling, wire.stop_sibling):
            sibling = _wire.schematic_end(wire, sibling)

            if isinstance(sibling, _splice.Splice):
                ends.append(sibling)
            elif isinstance(sibling, _terminal.Terminal):
                housing = _node_housing(sibling)
                if housing is not None:
                    ends.append(housing)

        if len(ends) != 2 or ends[0] is ends[1]:
            continue

        key = frozenset(ends)
        weights[key] = weights.get(key, 0) + 1

    return weights


@_check_types.do
def _average_od_mm(project: "_project.Project") -> float:
    """
    Get the average outside diameter of the connected schematic wires.

    :param project: Project whose wires are averaged.
    :type project: :class:`~harness_designer.objects.project.Project`

    :returns: Average diameter in mm, or 1.0 when no wire is connected.
    :rtype: float
    """

    ods = [float(w.objschematic._part.od_mm) for w in project.schematic_wires if w.is_connected]  # NOQA
    if not ods:
        return 1.0

    return sum(ods) / len(ods)


@_check_types.do
def _min_separation(node_a, node_b, half_extents: dict, weight: int, avg_od_mm: float) -> float:
    """
    Compute the smallest allowed center to center distance of two nodes.

    It is both footprints' radii (the larger half dimension of each), plus the
    ``housing_spacing`` clearance, plus room for the wires that have to be routed
    through the gap.

    :param node_a: First node.
    :type node_a: :class:`~harness_designer.objects.housing.Housing` |
                  :class:`~harness_designer.objects.splice.Splice`

    :param node_b: Second node.
    :type node_b: :class:`~harness_designer.objects.housing.Housing` |
                  :class:`~harness_designer.objects.splice.Splice`

    :param half_extents: ``{node: (half_width, half_height)}`` of every node.
    :type half_extents: dict

    :param weight: Number of wires connecting the two nodes.
    :type weight: int

    :param avg_od_mm: Average wire diameter in mm.
    :type avg_od_mm: float

    :returns: The distance in mm.
    :rtype: float
    """

    half_w_a, half_h_a = half_extents[node_a]
    half_w_b, half_h_b = half_extents[node_b]
    radius_a = max(half_w_a, half_h_a)
    radius_b = max(half_w_b, half_h_b)

    bundle_margin = weight * (avg_od_mm + Config.layout.wire_spacing)

    return radius_a + radius_b + Config.layout.housing_spacing + bundle_margin


@_check_types.do
def _force_layout(project: "_project.Project", nodes: list, edge_weights: dict) -> dict:
    """
    Run the bounded force directed layout.

    Each connected pair gets an attractive spring scaled by its wire count (more
    heavily wired pairs pull closer) and every pair repels with an inverse square
    force, boosted when closer than its :func:`_min_separation`, so the result
    does not converge tighter than routing could later fit. It stops after a fixed
    number of iterations or once the total movement is negligible.

    :param project: Project being arranged, used for the average wire diameter.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param nodes: Housings and splices to place.
    :type nodes: list

    :param edge_weights: Result of :func:`_edge_weights`.
    :type edge_weights: dict

    :returns: ``{node: (x, z)}`` positions, empty when there are no nodes.
    :rtype: dict
    """

    if not nodes:
        return {}

    half_extents = {n: _footprint_half_extent(n) for n in nodes}
    avg_od_mm = _average_od_mm(project)

    positions = {node: list(_node_center(node)) for node in nodes}

    for _iteration in range(_MAX_ITERATIONS):
        forces = {node: [0.0, 0.0] for node in nodes}

        for a_idx, node_a in enumerate(nodes):
            ax, az = positions[node_a]
            for node_b in nodes[a_idx + 1:]:
                bx, bz = positions[node_b]
                dx, dz = bx - ax, bz - az
                dist = max((dx * dx + dz * dz) ** 0.5, 1e-6)
                ux, uz = dx / dist, dz / dist

                weight = edge_weights.get(frozenset((node_a, node_b)), 0)
                min_sep = _min_separation(node_a, node_b, half_extents, weight, avg_od_mm)

                f_attract = 0.0
                if weight > 0:
                    f_attract = _K_ATTRACT * weight * (dist - min_sep)

                f_repel = _K_REPEL / (dist * dist)
                overlap = min_sep - dist
                if overlap > 0.0:
                    f_repel += overlap * 10.0

                f = f_attract - f_repel

                forces[node_a][0] += ux * f
                forces[node_a][1] += uz * f
                forces[node_b][0] -= ux * f
                forces[node_b][1] -= uz * f

        total_displacement = 0.0
        for node in nodes:
            fx, fz = forces[node]
            positions[node][0] += fx
            positions[node][1] += fz
            total_displacement += (fx * fx + fz * fz) ** 0.5

        if total_displacement < _CONVERGENCE_EPS:
            break

    return {node: (positions[node][0], positions[node][1]) for node in nodes}


@_check_types.do
def _snap_and_resolve(nodes: list, positions: dict) -> dict:
    """
    Snap positions to the routing grid and push apart overlapping nodes.

    The grid is ``Config.editor_schematic.layout.routing_grid``. Snapping moves a
    node at most half a cell, so a handful of cheap passes of pushing one node of
    each overlapping pair by a grid step settles it. At most 20 passes are made.

    :param nodes: Housings and splices being placed.
    :type nodes: list

    :param positions: ``{node: (x, z)}`` from :func:`_force_layout`.
    :type positions: dict

    :returns: ``{node: (x, z)}`` snapped positions.
    :rtype: dict
    """

    grid = Config.layout.routing_grid
    half_extents = {n: _footprint_half_extent(n) for n in nodes}

    snapped = {}
    for node in nodes:
        x, z = positions[node]
        snapped[node] = [round(x / grid) * grid, round(z / grid) * grid]

    for _pass in range(20):
        moved = False
        for a_idx, node_a in enumerate(nodes):
            ax, az = snapped[node_a]
            half_w_a, half_h_a = half_extents[node_a]
            for node_b in nodes[a_idx + 1:]:
                bx, bz = snapped[node_b]
                half_w_b, half_h_b = half_extents[node_b]

                rect_a = (ax - half_w_a, az - half_h_a, ax + half_w_a, az + half_h_a)
                rect_b = (bx - half_w_b, bz - half_h_b, bx + half_w_b, bz + half_h_b)

                if not _rects_overlap(rect_a, rect_b):
                    continue

                dx, dz = bx - ax, bz - az
                dist = max((dx * dx + dz * dz) ** 0.5, 1e-6)
                push = grid
                ux, uz = dx / dist, dz / dist

                snapped[node_b][0] = round((bx + ux * push) / grid) * grid
                snapped[node_b][1] = round((bz + uz * push) / grid) * grid
                moved = True

        if not moved:
            break

    return {node: tuple(snapped[node]) for node in nodes}


@_check_types.do
def _rects_overlap(a: tuple[float, float, float, float],
                   b: tuple[float, float, float, float]) -> bool:
    """
    Test whether two rectangles overlap. Touching edges do not count.

    :param a: ``(min_x, min_z, max_x, max_z)`` of the first rectangle.
    :type a: tuple[float, float, float, float]

    :param b: ``(min_x, min_z, max_x, max_z)`` of the second rectangle.
    :type b: tuple[float, float, float, float]

    :returns: True when they overlap.
    :rtype: bool
    """

    a_min_x, a_min_z, a_max_x, a_max_z = a
    b_min_x, b_min_z, b_max_x, b_max_z = b

    return not (a_max_x <= b_min_x or b_max_x <= a_min_x
                or a_max_z <= b_min_z or b_max_z <= a_min_z)


@_check_types.do
def _apply_positions(positions: dict) -> None:
    """
    Write the arranged positions to each node's ``position2d``.

    Housings and splices both expose the same ``db_obj.position2d``.

    :param positions: ``{node: (x, z)}`` to apply.
    :type positions: dict
    """

    for node, (x, z) in positions.items():
        position = node.db_obj.position2d

        # the layout works with the middle of each footprint, which a resized housing has off its position
        offset_x, offset_z = node.objschematic.centre_offset()
        x -= offset_x
        z -= offset_z

        with position:
            position.x = x
            position.z = z

        # leaving the "with" block tells no one (see Housing.move_to)
        position._process_callbacks()  # NOQA


@_check_types.do
def _path_length(start: tuple[float, float], stop: tuple[float, float],
                 waypoints: list[tuple[float, float]]) -> float:
    """
    Get the right angled (Manhattan) length of a routed path.

    :param start: ``(x, z)`` of the start.
    :type start: tuple[float, float]

    :param stop: ``(x, z)`` of the end.
    :type stop: tuple[float, float]

    :param waypoints: ``(x, z)`` points between the ends, in order.
    :type waypoints: list[tuple[float, float]]

    :returns: Sum of the X and Z distances of every leg, in mm.
    :rtype: float
    """

    points = [start] + waypoints + [stop]
    total = 0.0
    for (x1, z1), (x2, z2) in zip(points, points[1:]):
        total += abs(x2 - x1) + abs(z2 - z1)

    return total


@_check_types.do
def _score_rotation(project: "_project.Project", housing: "_housing_obj.Housing") -> float:
    """
    Score a housing at its current angle by routing its wires.

    The score is the total routed length of every wire attached to the housing plus
    a penalty for each bend. No waypoints are saved.

    :param project: Project being arranged.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param housing: Housing being scored.
    :type housing: :class:`~harness_designer.objects.housing.Housing`

    :returns: The score, lower is better.
    :rtype: float
    """

    score = 0.0
    for wire in _wire_reroute.wires_attached_to(housing):
        start = wire.db_obj.start_position2d
        stop = wire.db_obj.stop_position2d

        waypoints = _wire_routing.route(
            project, (float(start.x), float(start.z)), (float(stop.x), float(stop.z)),
            ignore_wire=wire)

        score += _path_length(
            (float(start.x), float(start.z)), (float(stop.x), float(stop.z)), waypoints)
        score += _BEND_PENALTY_MM * len(waypoints)

    return score


@_check_types.do
def _best_rotation(project: "_project.Project", housing: "_housing_obj.Housing") -> None:
    """
    Leave a housing at the best of the four quarter turn angles.

    Each candidate is scored by actually routing the attached wires against it, so
    the router itself is the scoring function.

    :param project: Project being arranged.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param housing: Housing to orient.
    :type housing: :class:`~harness_designer.objects.housing.Housing`
    """

    angle = housing.db_obj.angle2d

    best_angle = angle.y
    best_score = None

    for candidate in _ROTATION_CANDIDATES:
        angle.y = candidate
        score = _score_rotation(project, housing)

        if best_score is None or score < best_score:
            best_score = score
            best_angle = candidate

    angle.y = best_angle


@_check_types.do
def auto_arrange(project: "_project.Project") -> None:
    """
    Rearrange every housing and splice by connectivity and reroute all wires.

    Positions come from the force directed layout, then each housing gets its best
    rotation. Wires of shielded cables are routed first, as a group through their
    shield rings. The other connected wires follow, junction wires first so they
    claim their lanes around a junction terminal's pushed out attach point before
    anything else routes near it, and thickest first within each group.

    :param project: Project to arrange.
    :type project: :class:`~harness_designer.objects.project.Project`
    """

    nodes = list(project.housings) + list(project.splices)
    if not nodes:
        return

    edge_weights = _edge_weights(project)

    positions = _force_layout(project, nodes, edge_weights)
    positions = _snap_and_resolve(nodes, positions)
    _apply_positions(positions)

    for housing in project.housings:
        _best_rotation(project, housing)

    # Junction wires first (see wire_routing.reroute.is_junction_wire's own
    # docstring), so they claim their lanes around a junction terminal's
    # own pushed-out attach point before anything else routes near it;
    # within each of those two groups, thickest-first as before.
    #
    # The wires of shielded cables are routed FIRST (user, 2026-11-12), as a group through their shield rings.
    connected = [w for w in project.schematic_wires if w.is_connected]

    for cable in _wire_reroute.shield_cables(connected):
        _wire_reroute.route_shield_group(project, cable)

    for wire in sorted(
            (w for w in connected if not _wire_reroute.is_shield_group_wire(w)),
            key=lambda w: (not _wire_reroute.is_junction_wire(w), -float(w.objschematic._part.od_mm))):  # NOQA
        _wire_reroute.reroute_wire(project, wire)
