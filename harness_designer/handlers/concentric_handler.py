# © 2025-2026 Kevin G. Schlosser

"""Wires in a concentric: adding one, planning where they sit, and building
what the concentric section widget (``ui.concentric_section``) shows.

**What "in a concentric" means.** A wire is in a concentric when a
``pjt_concentric_wires`` row of one of its layers names it (nothing reads the
``concentric_id`` tag of a wire's ``pjt_wire_paths`` rows). A new wire goes in
the outermost layer; a concentric with no layers gets layer 0.

**Cables.** A cable is one member of a layer, of its own outside diameter. Its
row is in ``pjt_bundle_cables`` (:mod:`~harness_designer.database.project_db.pjt_bundle_cable`),
which also says it is in the bundle. A layer's ``members`` are its wire rows and
cable rows together; both answer ``member``, ``member_id`` and ``is_cable``.

**Which concentric a bundle or a branch uses.** The bundle decides. A bundle
uses its own, else the first one belonging to a branch plugged into either end.
A branch with a bundle plugged into it uses whatever that bundle uses, so both
show the same section; only a branch with no bundle has one of its own
(:func:`find_concentric_for_bundle` / :func:`find_concentric_for_branch`,
read-only; :func:`concentric_for_bundle` / :func:`concentric_for_branch` make one
only when there is none). Using a branch's concentric for a bundle deliberately
does NOT write the bundle's id onto it: that would make ``bundle_diameter`` read
the shared concentric's layer as that bundle's size, which it has never done.

**Layer diameters are NOT touched, beyond one case.** ``bundle_diameter.
_wires_diameter`` takes the OUTERMOST layer's ``diameter`` as the bundle's size
the moment its concentric has any layer, so writing a placeholder -- or this
module's interim layout figure -- into one would silently resize the bundle in
3D and on the peg board. A new first layer is therefore given the diameter the
bundle has right now (its wires' estimate, else the attached branch's own
diameter, else the wire's own OD), which changes nothing; an existing layer's
diameter is never rewritten.

**The layout is interim until the user asks for a re-pack.** After a wire is added
every cable of the concentric is packed as tightly as it can be inside a circle
(``ui.concentric_section.packing``) and its place stored in its ``point2d``
(:func:`plan_inputs`, ``pack_circles``, :func:`apply_plan`; the packing takes
seconds for a big cable, so each section runs it on a task thread of its own).
The layer rules (MIL-STD-339 and the user's own) run only when the user asks:
:func:`repack` solves the layers (``concentric.pack``), asks
the user the questions only they can answer (and saves the answers, see
``concentric.decisions``), and :func:`apply_layout` writes the result. That one
DOES write each layer's ``diameter`` -- the true diameter of the twisted cable --
and ``bundle_diameter`` reads the outermost layer's, so a re-pack can resize the
bundle on purpose.

**The cables are drawn from what the catalog knows**, which has no jacket flag
and no jacket or shield thickness: a coaxial part or a shielded part gets a
shield and a jacket (``_SHIELD_FRACTION`` / ``_JACKET_FRACTION`` of its OD), any
other wire none (several conductors are a twisted group).
"""

from typing import TYPE_CHECKING, Union as _Union, Any
from collections.abc import Callable

import dataclasses
import operator
import re

from . import bundle_diameter as _bundle_diameter
from ..concentric import ai as _concentric_ai
from ..concentric import decisions as _decisions
from ..concentric import pack as _pack
from ..concentric import positions as _positions
from ..database import id_generator as _id_generator
from ..ui.concentric_section import section_model as _section_model
from .. import task_threads as _task_threads
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..database.project_db import pjt_bases as _pjt_bases
    from ..database.project_db import pjt_bundle as _pjt_bundle
    from ..database.project_db import pjt_transition as _pjt_transition
    from ..database.project_db import pjt_transition_branch as _pjt_transition_branch
    from ..database.project_db import pjt_concentric as _pjt_concentric
    from ..database.project_db import pjt_concentric_layer as _pjt_concentric_layer
    from ..database.project_db import pjt_concentric_wire as _pjt_concentric_wire
    from ..database.project_db import pjt_bundle_cable as _pjt_bundle_cable
    from ..database.project_db import pjt_wire as _pjt_wire


# Not in the catalog data; proportions of the overall OD.
_SHIELD_FRACTION = 0.04
_JACKET_FRACTION = 0.10

# A colour the catalog left unset draws as light grey; a coax's dielectric is near white.
_NEUTRAL_RGB = (200, 200, 200)
_DIELECTRIC_RGB = (240, 240, 240)

# Air kept between cables by the interim layout, and the margin drawn round the bundle outline.
_PACK_GAP_MM = 0.05
_OUTLINE_MARGIN_MM = 0.3


@_check_types.do
def _is_set(db_id: bytes | None) -> bool:
    """
    Check whether a catalog reference is set.

    :param db_id: Id held by the referencing column.
    :type db_id: bytes | None

    :returns: ``True`` when there is an id and it is not the nil id the database
              uses for "none".
    :rtype: bool
    """

    return db_id is not None and db_id != _id_generator.NIL_UUID.bytes


@_check_types.do
def _has_color(color_id: bytes | None) -> bool:
    """
    Whether a part's color id names a color.

    Not the same test as :func:`_is_set`: the nil id is a color (Black), and "no
    color" (a wire with no jacket or no stripe) is a row of its own,
    ``id_generator.NO_COLOR_UUID``, for which a part's ``stripe_color`` is ``None``.

    :param color_id: A part's ``color_id`` or ``stripe_color_id``.
    :type color_id: bytes | None

    :returns: ``True`` when there is a color to show.
    :rtype: bool
    """

    return color_id is not None and color_id != _id_generator.NO_COLOR_UUID.bytes


@_check_types.do
def _rgb(color: Any) -> tuple[int, int, int]:
    """
    Get the red, green and blue of a catalog color.

    :param color: A catalog
                  :class:`~harness_designer.database.global_db.color.Color`; its
                  ``rgb`` has four values and the alpha is dropped.
    :type color: Any

    :returns: ``(red, green, blue)``.
    :rtype: tuple[int, int, int]
    """

    red, green, blue, _alpha = color.rgb
    return int(red), int(green), int(blue)


@_check_types.do
def _cable_for(part: Any, key: bytes) -> _section_model.CableSpec:
    """
    Build the cable that a catalog wire part is drawn as.

    A coaxial part gets one conductor, a shield and a jacket; a shielded part gets
    a shield and a jacket around its conductors; any other part gets neither. See
    the module docstring for what is assumed because the catalog lacks it. A color
    the catalog left unset draws as light grey, and the conductor metal defaults to
    copper.

    :param part: The catalog wire part.
    :type part: Any

    :param key: Key of the cable in the section, the wire's row id.
    :type key: bytes

    :returns: The cable specification, fitted to the part's outside diameter.
    :rtype: :class:`~harness_designer.ui.concentric_section.section_model.CableSpec`
    """

    od = float(part.od_mm or 0.0)
    conductor_dia = float(part.conductor_dia_mm or 0.0)
    count = int(part.num_conductors or 1)

    insulation = _NEUTRAL_RGB
    if _has_color(part.color_id):
        insulation = _rgb(part.color)

    stripe = None
    if _has_color(part.stripe_color_id):
        stripe = _rgb(part.stripe_color)

    metal = _section_model.conductor_rgb('copper')
    if _is_set(part.core_material_id):
        metal = _rgb(part.core_material.color)

    wire_type = ''
    if _is_set(part.wire_type_id):
        wire_type = part.wire_type.name or ''

    if wire_type.lower() == 'coaxial':
        shield = _section_model.ShieldSpec(od * _SHIELD_FRACTION)
        jacket = _section_model.JacketSpec(od * _JACKET_FRACTION, insulation)
        return _section_model.CableSpec.fit_to_od(
            key, 1, od, conductor_dia, metal, _DIELECTRIC_RGB, None, shield, jacket)

    if part.shielded:
        shield = _section_model.ShieldSpec(od * _SHIELD_FRACTION)
        jacket = _section_model.JacketSpec(od * _JACKET_FRACTION, insulation)
        return _section_model.CableSpec.fit_to_od(
            key, count, od, conductor_dia, metal, _DIELECTRIC_RGB, None, shield, jacket)

    return _section_model.CableSpec.fit_to_od(key, count, od, conductor_dia, metal, insulation, stripe)


@_check_types.do
def _gauge_text(awg: Any, mm2: Any) -> str:
    """
    Format a wire's size for display.

    :param awg: The part's AWG size, or ``None``.
    :type awg: Any

    :param mm2: The part's cross section in square millimetres, or ``None``.
    :type mm2: Any

    :returns: Text such as ``18 AWG / 0.75 mm²`` with whichever of the two the part
              has (the circuit editor's wording), empty when it has neither.
    :rtype: str
    """

    parts = []
    if awg is not None:
        parts.append(f'{awg} AWG')

    if mm2 is not None:
        parts.append(f'{mm2} mm²')

    return ' / '.join(parts)


@_check_types.do
def _detail_for(part: Any, layer: "_pjt_concentric_layer.PJTConcentricLayer") -> _section_model.WireDetail:
    """
    Build what the information pane shows for a wire or a cable, from its part.

    :param part: The member's catalog part.
    :type part: Any

    :param layer: The concentric layer it sits in.
    :type layer: :class:`~harness_designer.database.project_db.pjt_concentric_layer.PJTConcentricLayer`

    :returns: The details, without anything from a circuit.
    :rtype: :class:`~harness_designer.ui.concentric_section.section_model.WireDetail`
    """

    detail = _section_model.WireDetail(
        name=part.part_number or 'Wire', part_number=part.part_number or '',
        size=_gauge_text(part.size_awg, part.size_mm2), conductors=int(part.num_conductors or 1),
        shielded=bool(part.shielded), layer=f'Layer {layer.idx + 1}')

    if _has_color(part.color_id):
        detail.color = part.color.name or ''

    if _has_color(part.stripe_color_id):
        detail.stripe_color = part.stripe_color.name or ''

    if _is_set(part.material_id):
        detail.insulation = part.material.name or ''

    if _is_set(part.core_material_id):
        core = part.core_material
        detail.conductor_material = core.description or core.symbol or ''

    return detail


@_check_types.do
def _add_circuit_detail(detail: _section_model.WireDetail, wire: "_pjt_wire.PJTWire", solutions: dict) -> None:
    """
    Add what a wire's circuit says to its details.

    The current and the temperature are what the circuit solver finds; they stay
    ``None`` for a wire in no circuit. A cable has no circuit of its own (its
    conductors do), so this is for wires only.

    :param detail: The details to fill in.
    :type detail: :class:`~harness_designer.ui.concentric_section.section_model.WireDetail`

    :param wire: Database row of the wire.
    :type wire: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :param solutions: Cache of solver results keyed by circuit id, so each circuit
                      is solved only once; it is filled in here.
    :type solutions: dict
    """

    circuit = wire.circuit
    if circuit is None:
        return

    detail.name = f'Circuit {circuit.circuit_num}'

    if circuit.db_id not in solutions:
        solutions[circuit.db_id] = circuit.solve()

    solution = solutions[circuit.db_id]
    if solution is not None:
        detail.current_a = solution.amps.get(wire.db_id)
        detail.max_temp_c = solution.temperature.get(wire.db_id)
        detail.over_temp = wire.db_id in solution.over_temp
        detail.runaway = wire.db_id in solution.runaway


@_check_types.do
def find_concentric_for_bundle(bundle: "_pjt_bundle.PJTBundle") -> _Union["_pjt_concentric.PJTConcentric", None]:
    """
    Find the concentric a bundle uses, without changing anything.

    :param bundle: Database row of the bundle.
    :type bundle: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The bundle's own concentric, else the first one belonging to a
              transition branch plugged into either end, or ``None`` if neither has
              one.
    :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric` | None
    """

    own = bundle.concentric
    if own is not None:
        return own

    for branch in _bundle_diameter._attached_branches(bundle):  # NOQA
        shared = branch.concentric
        if shared is not None:
            return shared

    return None


@_check_types.do
def find_concentric_for_branch(branch: "_pjt_transition_branch.PJTTransitionBranch") -> _Union["_pjt_concentric.PJTConcentric", None]:
    """
    Find the concentric a transition branch uses, without changing anything.

    A branch with a bundle plugged into it shows exactly what that bundle shows,
    so it uses whatever :func:`find_concentric_for_bundle` gives the bundle. Only
    a branch with no bundle has a concentric of its own.

    :param branch: Database row of the transition branch.
    :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

    :returns: The attached bundle's concentric, or the branch's own when no bundle
              is attached, or ``None`` if there is none.
    :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric` | None
    """

    bundle = branch.bundle
    if bundle is not None:
        return find_concentric_for_bundle(bundle)

    return branch.concentric


@_check_types.do
def concentric_for_bundle(ptables: "_pjt_bases.PJTTables", bundle: "_pjt_bundle.PJTBundle") -> "_pjt_concentric.PJTConcentric":
    """
    Get the concentric a bundle uses, making an empty one if there is none.

    The lookup is that of :func:`find_concentric_for_bundle`; a new concentric is
    given to the bundle itself.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param bundle: Database row of the bundle.
    :type bundle: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The concentric.
    :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`
    """

    found = find_concentric_for_bundle(bundle)
    if found is not None:
        return found

    return ptables.pjt_concentrics_table.insert(bundle.db_id, None)


@_check_types.do
def concentric_for_branch(ptables: "_pjt_bases.PJTTables", branch: "_pjt_transition_branch.PJTTransitionBranch") -> "_pjt_concentric.PJTConcentric":
    """
    Get the concentric a branch uses, making an empty one if there is none.

    The lookup is that of :func:`find_concentric_for_branch`; a new concentric is
    given to the attached bundle, or to the branch itself when it has none.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param branch: Database row of the transition branch.
    :type branch: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

    :returns: The concentric.
    :rtype: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`
    """

    found = find_concentric_for_branch(branch)
    if found is not None:
        return found

    bundle = branch.bundle
    if bundle is not None:
        return concentric_for_bundle(ptables, bundle)

    return ptables.pjt_concentrics_table.insert(None, branch.db_id)


@_check_types.do
def connected_transitions(concentric: "_pjt_concentric.PJTConcentric") -> list["_pjt_transition.PJTTransition"]:
    """
    Find the transitions a concentric's section belongs to.

    Those its bundle plugs into, and the one whose branch owns it, each once.

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: The transitions.
    :rtype: list[:class:`~harness_designer.database.project_db.pjt_transition.PJTTransition`]
    """

    branches = []

    bundle = concentric.bundle
    if bundle is not None:
        branches.extend(_bundle_diameter._attached_branches(bundle))  # NOQA

    own = concentric.transition_branch
    if own is not None:
        branches.append(own)

    transitions = {}
    for branch in branches:
        transition = branch.transition
        transitions[transition.db_id] = transition

    return list(transitions.values())


@_check_types.do
def _entries(concentric: "_pjt_concentric.PJTConcentric") -> list[tuple["_pjt_concentric_layer.PJTConcentricLayer", "_pjt_concentric_wire.PJTConcentricWire | _pjt_bundle_cable.PJTBundleCable"]]:
    """
    List every member row of a concentric, wires and cables, together with its layer.

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: ``(layer, member row)`` pairs, innermost layer first, then by place
              in the layer.
    :rtype: list[tuple[PJTConcentricLayer, PJTConcentricWire | PJTBundleCable]]
    """

    entries = []
    for layer in concentric.layers:
        for row in sorted(layer.members, key=operator.attrgetter('idx')):
            entries.append((layer, row))

    return entries


@_check_types.do
def needs_plan(concentric: "_pjt_concentric.PJTConcentric") -> bool:
    """
    Check whether two wires of a concentric sit on the same spot.

    That is the state a concentric is in until it is planned, both one made by
    ``transition_handler._create_branch_concentric`` (every wire at the origin) and
    one made by a drop.

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: ``True`` when at least two places match to six decimals.
    :rtype: bool
    """

    places = []
    for _layer, concentric_wire in _entries(concentric):
        point = concentric_wire.position2d
        places.append((round(point.x, 6), round(point.y, 6)))

    return len(set(places)) < len(places)


@_check_types.do
def plan_inputs(
        concentric: "_pjt_concentric.PJTConcentric"
) -> tuple[list["_pjt_concentric_wire.PJTConcentricWire"], tuple[float, ...]]:
    """
    Read what planning a concentric's layout needs from the database.

    Planning is in three steps so that the slow one can run on a task thread:
    this (main thread), then ``packing.pack_circles`` of the radii (any thread; it
    touches nothing else), then :func:`apply_plan` (main thread).

    INTERIM: the packing is the tightest circle packing of the cables (see the
    module docstring), not the layer plan of MIL-STD-339.

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: The wire rows and, in the same order, each one's packing radius.
    :rtype: tuple[list[:class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWire`],
            tuple[float, ...]]
    """

    rows = []
    radii = []

    for _layer, row in _entries(concentric):
        member = row.member
        rows.append(row)
        radii.append(_cable_for(member.part, member.db_id).radius_mm + _PACK_GAP_MM)

    return rows, tuple(radii)


@_check_types.do
def apply_plan(rows: list["_pjt_concentric_wire.PJTConcentricWire"], centers: tuple[tuple[float, float], ...]) -> None:
    """
    Store the places a packing gave the wires.

    A layer's diameter is never written.

    :param rows: The wire rows :func:`plan_inputs` returned.
    :type rows: list[:class:`~harness_designer.database.project_db.pjt_concentric_wire.PJTConcentricWire`]

    :param centers: One ``(x, y)`` per row, in the same order.
    :type centers: tuple[tuple[float, float], ...]
    """

    for concentric_wire, (x, y) in zip(rows, centers):
        point = concentric_wire.position2d
        with point:
            point.x = x
            point.y = y

        # `with point:` batches the writes but does not fire the bound callbacks, which is what stores the point
        point._process_callbacks()  # NOQA


@_check_types.do
def _first_layer_diameter(concentric: "_pjt_concentric.PJTConcentric", wire: "_pjt_wire.PJTWire") -> float:
    """
    Get the diameter to give a concentric's new first layer.

    It is what the bundle is right now, so creating the layer changes nothing: the
    wire-driven diameter of the bundle, else the transition branch's diameter, else
    the wire's own outside diameter.

    :param concentric: The concentric that gets the layer.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :param wire: The wire being added.
    :type wire: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :returns: The diameter in millimetres.
    :rtype: float
    """

    bundle = concentric.bundle
    if bundle is not None:
        diameter = _bundle_diameter.wires_diameter(bundle)
        if diameter is not None:
            return diameter

    branch = concentric.transition_branch
    if branch is not None:
        return branch.diameter

    return float(wire.part.od_mm or 0.0)


@_check_types.do
def add_wire(ptables: "_pjt_bases.PJTTables", concentric: "_pjt_concentric.PJTConcentric",
             wire: "_pjt_wire.PJTWire") -> bool:
    """
    Add a wire to a concentric's outermost layer.

    Layer 0 is made first when the concentric has no layer. The new wire is put on
    top of one already there, so :func:`needs_plan` is true until the layout has
    been planned again (the section does that when it reloads). The layer's wire
    and filler counts are brought up to date.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :param wire: Database row of the wire.
    :type wire: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

    :returns: ``False`` if the wire is already in the concentric (nothing is
              changed), else ``True``.
    :rtype: bool
    """

    entries = _entries(concentric)

    for _layer, row in entries:
        if row.member_id == wire.db_id:
            return False

    layers = concentric.layers
    if layers:
        layer = layers[-1]
    else:
        layer = ptables.pjt_concentric_layers_table.insert(
            0, 0, 0, concentric.db_id, _first_layer_diameter(concentric, wire))

    x = 0.0
    y = 0.0

    # two wires on one spot is what tells needs_plan the layout has to be worked out again
    if entries:
        spot = entries[0][1].position2d
        x = spot.x
        y = spot.y

    point = ptables.pjt_points2d_table.insert(x, y, 0.0)
    ptables.pjt_concentric_wires_table.insert(
        layer.db_id, len(layer.members), wire.db_id, point.db_id, bool(wire.is_filler_wire))

    # num_fillers counts the dummy wires of a solved ring, which have no rows; a real filler wire is one of num_wires
    layer.num_wires = len(layer.members)
    return True


@_check_types.do
def build_section(concentric: "_pjt_concentric.PJTConcentric") -> tuple[_section_model.SectionSpec, dict]:
    """
    Build what the section widget shows for a concentric.

    Wires and cables are placed where they are stored, and the details of each are
    keyed by its row id, which is also its key in the section.

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: ``(section, details)``.
    :rtype: tuple[SectionSpec, dict]
    """

    placed = []
    details = {}
    solutions = {}

    for layer, row in _entries(concentric):
        member = row.member
        part = member.part

        point = row.position2d
        placed.append(_section_model.PlacedCable(_cable_for(part, member.db_id), point.x, point.y))
        detail = _detail_for(part, layer)

        if row.is_cable:
            detail.name = member.name or part.part_number or 'Cable'
        else:
            _add_circuit_detail(detail, member, solutions)

        details[member.db_id] = detail

    run_length = 0.0
    bundle = concentric.bundle
    if bundle is not None:
        run_length = float(bundle.length_mm or 0.0)

    section = _section_model.SectionSpec(placed, run_length_mm=run_length)
    section.envelope_dia_mm = 2.0 * (section.content_radius_mm() + _OUTLINE_MARGIN_MM)

    return section, details


# ---------------------------------------------------------------------------------------------------------------------
# The layer solver: re-pack on request

# What the user is asked through: ``ask(title, text, options, default)`` returns ``(index of the chosen option, the user's
# reason)``, or ``None`` when the user cancels. The dialog lives in ``ui.dialogs.concentric_layout_dialog``.
Asker = Callable[[str, str, list[str], int | None], tuple[int, str] | None]

_CORE_OF = re.compile(r'core of (\d+)')


@_check_types.do
def elements_for(concentric: "_pjt_concentric.PJTConcentric") -> tuple[list[_pack.Element], dict[bytes, "_pjt_concentric_wire.PJTConcentricWire"]]:
    """
    Get the wires and cables of a concentric as the layer solver sees them.

    Each is one element whatever it is: a cable (a twisted or jacketed
    multi-conductor part) counts as ONE wire. The diameter is the part's overall
    (maximum) diameter. The breakout order is not known yet (``None``): nothing
    writes which transition branch a wire takes, see
    ``database/project_db/MAP.md`` (``pjt_wire_path.py``).

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: The solver elements, and each member's row keyed by the wire's or
              cable's row id.
    :rtype: tuple[list[Element], dict[bytes, PJTConcentricWire]]

    :raises ValueError: When a wire's part has no outer diameter.
    """

    elements = []
    rows = {}

    for _layer, row in _entries(concentric):
        member = row.member
        diameter = float(member.part.od_mm or 0.0)

        if diameter <= 0.0:
            raise ValueError(f'wire {member.part.part_number or member.db_id.hex()} has no outer diameter in the catalog')

        elements.append(_pack.Element(member.db_id, diameter))
        rows[member.db_id] = row

    return elements, rows


@_check_types.do
def _default_index(options: list[str], precedent: Any) -> int | None:
    """
    Get the option that an earlier decision points at.

    :param options: The options of the question being asked.
    :type options: list[str]

    :param precedent: An earlier decision for a similar situation, or ``None``.
    :type precedent: Any

    :returns: Index of the option with the same text, else of the option with the
              same "core of N" size, or ``None`` when there is no precedent or
              nothing matches.
    :rtype: int | None
    """

    if precedent is None:
        return None

    answer = precedent.decision.answer

    if answer in options:
        return options.index(answer)

    wanted = _CORE_OF.search(answer)

    if wanted is not None:
        for index, option in enumerate(options):
            found = _CORE_OF.search(option)

            if found is not None and found.group(1) == wanted.group(1):
                return index

    return None


@dataclasses.dataclass
class RepackPlan:
    """
    A concentric that has been solved but not yet written.

    It holds what :func:`complete_repack` needs. Attributes:

    * ``concentric``: The concentric row that was solved.
    * ``elements``: The solver elements, one per wire.
    * ``rows``: Each wire's concentric row, keyed by the wire's row id.
    * ``result``: The solver's result (``concentric.pack.Result``).
    * ``store``: The decision memory
                 (``concentric.decisions.DecisionStore``).
    """

    concentric: Any
    elements: list
    rows: dict
    result: Any  # pack.Result
    store: Any  # decisions.DecisionStore

    @property
    def diameters(self) -> dict:
        """
        Get the diameter of every wire of the plan.

        :returns: Diameters in millimetres keyed by wire row id.
        :rtype: dict
        """

        return {element.id: element.diameter for element in self.elements}


@_check_types.do
def _ask_question(store: _decisions.DecisionStore, asker: Callable, question: "_pack.Unresolved",
                  proposal: _concentric_ai.Proposal | None = None) -> int | None:
    """
    Ask the user one question and save the answer.

    The AI's recommendation, else an earlier decision for a similar situation, is
    the preselected answer. The answer is saved as ``accepted_ai`` or
    ``corrected_ai`` when the AI recommended one, else as the user's own.

    :param store: The decision memory.
    :type store: :class:`~harness_designer.concentric.decisions.DecisionStore`

    :param asker: How to ask the user, an :data:`Asker`.
    :type asker: Callable

    :param question: The question the solver left open.
    :type question: :class:`~harness_designer.concentric.pack.Unresolved`

    :param proposal: The AI's recommendation, if it was asked.
    :type proposal: :class:`~harness_designer.concentric.ai.Proposal` | None

    :returns: Index of the chosen option, or ``None`` when the user cancelled
              (nothing is saved then).
    :rtype: int | None
    """

    precedent = store.default_for(question.situation)
    default = _default_index(question.options, precedent)
    text = question.situation.text

    if proposal is not None:
        default = proposal.index
        text += f'\n\nThe AI recommends option {proposal.index + 1}: {proposal.explanation}'

    if precedent is not None:
        text += f'\n\nEarlier you answered a very similar question: "{precedent.decision.answer}"'

        if precedent.decision.reason:
            text += f' ({precedent.decision.reason})'

    answer = asker(question.question, text, question.options, default)

    if answer is None:
        return None

    index, reason = answer
    source = _decisions.SOURCE_USER

    if proposal is not None:
        source = _decisions.SOURCE_ACCEPTED_AI if index == proposal.index else _decisions.SOURCE_CORRECTED_AI

    store.record(question.situation, question.question, question.options, question.options[index], reason, source)
    return index


@_check_types.do
def apply_layout(ptables: "_pjt_bases.PJTTables", concentric: "_pjt_concentric.PJTConcentric", layout: "_pack.Layout",
                 rows: dict[bytes, "_pjt_concentric_wire.PJTConcentricWire"], places: dict[bytes, tuple[float, float]]) -> None:
    """
    Write a solved layout into a concentric.

    There is one layer row per layer of the layout (the core is layer 0). Every
    wire row is moved to its layer and place, and each layer gets its wire count,
    filler count, diameter, lay ratio, lay length and direction. Layer rows the
    layout no longer needs are deleted.

    :param ptables: The open project's tables.
    :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :param layout: The layout to write.
    :type layout: :class:`~harness_designer.concentric.pack.Layout`

    :param rows: Each wire's concentric row, keyed by the wire's row id.
    :type rows: dict[bytes, PJTConcentricWire]

    :param places: Each wire's ``(x, y)`` position, keyed by the wire's row id.
    :type places: dict[bytes, tuple[float, float]]
    """

    existing = sorted(concentric.layers, key=lambda row: row.idx)
    layers = []

    for index, planned in enumerate(layout.layers):
        if index < len(existing):
            layer = existing[index]
        else:
            layer = ptables.pjt_concentric_layers_table.insert(index, 0, 0, concentric.db_id, planned.diameter)

        layers.append(layer)

    for index, planned in enumerate(layout.layers):
        layer = layers[index]
        placed = planned.element_ids + planned.valley_ids

        for n, wire_id in enumerate(placed):
            row = rows[wire_id]
            row.layer_id = layer.db_id
            row.idx = n
            x, y = places[wire_id]
            point = row.position2d

            with point:
                point.x = x
                point.y = y

            # `with point:` batches the writes but does not fire the bound callbacks, which is what stores the point
            point._process_callbacks()  # NOQA

        layer.idx = index
        layer.num_wires = len(placed)
        layer.num_fillers = planned.fillers
        layer.diameter = planned.diameter
        layer.lay_ratio = planned.lay_ratio
        layer.lay_length = planned.lay_length
        layer.lay_direction = planned.direction

    for layer in existing[len(layout.layers):]:
        layer.delete()


@_check_types.do
def plan_repack(mainframe: Any, concentric: "_pjt_concentric.PJTConcentric") -> RepackPlan | None:
    """
    Solve a concentric's layers without writing anything.

    :param mainframe: The main window; its ``global_db`` holds the decision memory.
    :type mainframe: Any

    :param concentric: Database row of the concentric.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :returns: The plan, or ``None`` when the concentric holds no wires.
    :rtype: :class:`RepackPlan` | None

    :raises ValueError: When a wire has no outer diameter.
    """

    elements, rows = elements_for(concentric)

    if not elements:
        return None

    glb = mainframe.global_db
    store = _decisions.DecisionStore(glb.concentric_decisions_table, _decisions.current_user_id(glb.connector))

    # the solver works on the plain elements only, so it runs on a task thread while the window's events keep running
    task = _task_threads.submit(_pack.solve, elements, estimate=_task_threads.LONG_SECONDS)
    task.wait()

    if task.error is not None:
        raise task.error

    return RepackPlan(concentric, elements, rows, task.result, store)


@_check_types.do
def tradeoff_question(plan: RepackPlan) -> "_pack.Unresolved | None":
    """
    Get the question that makes the user choose between layouts.

    :param plan: A solved plan.
    :type plan: :class:`RepackPlan`

    :returns: The plan's ``core_tradeoff`` question, or ``None`` when there is only
              one layout.
    :rtype: :class:`~harness_designer.concentric.pack.Unresolved` | None
    """

    for question in plan.result.unresolved:
        if question.kind == 'core_tradeoff':
            return question

    return None


@_check_types.do
def complete_repack(mainframe: Any, plan: RepackPlan, asker: Callable,
                    proposal: _concentric_ai.Proposal | None = None) -> bool:
    """
    Ask what only the user can decide, save the answers and write the layout.

    The user first chooses the layout when there is more than one, then answers the
    follow-up questions about the chosen one. Cancelling, or not accepting the
    chosen layout in a follow-up, writes nothing and removes the decisions this run
    saved.

    :param mainframe: The main window; its ``project_db`` holds the project.
    :type mainframe: Any

    :param plan: The plan made by :func:`plan_repack`.
    :type plan: :class:`RepackPlan`

    :param asker: How to ask the user, an :data:`Asker`.
    :type asker: Callable

    :param proposal: What the AI recommended for the ``core_tradeoff`` question, if
                     it was asked. It is preselected, and what the user picks is
                     saved as ``accepted_ai`` or ``corrected_ai``. Questions the AI
                     put to the user meanwhile are saved too (kind
                     ``ai_question``).
    :type proposal: :class:`~harness_designer.concentric.ai.Proposal` | None

    :returns: ``True`` when a layout was written, ``False`` when the user
              cancelled.
    :rtype: bool
    """

    chosen = plan.result.layouts[0]
    question = tradeoff_question(plan)
    saved_before = len(plan.store.all())

    if question is not None:
        index = _ask_question(plan.store, asker, question, proposal)

        if index is None:
            return False

        chosen = question.layouts[index]

    for follow_up in _pack.unresolved_for(plan.elements, chosen):
        index = _ask_question(plan.store, asker, follow_up)

        if index is None or index != 0:
            # the user backed out: forget what this run saved
            for decision in plan.store.all()[saved_before:]:
                plan.store.delete(decision.id)

            return False

    if proposal is not None and question is not None:
        signature = question.situation.signature

        for asked in proposal.asked:
            plan.store.record(_decisions.Situation('ai_question', signature, asked.question), asked.question, asked.options,
                              asked.answer, asked.reason, _decisions.SOURCE_USER)

    apply_layout(mainframe.project_db, plan.concentric, chosen, plan.rows,
                 _positions.place(chosen, plan.diameters))
    return True


@_check_types.do
def repack(mainframe: Any, concentric: "_pjt_concentric.PJTConcentric", asker: Callable) -> bool:
    """
    Lay a concentric out again with the layer rules, without the AI.

    The solver returns every layout that no other beats; when there is more than
    one the user chooses (with an earlier similar choice offered as the default),
    and likewise for a wire that has to sit inside one that leaves later. Every
    answer is saved in the decision memory. Nothing is written when the user
    cancels.

    :param mainframe: The main window (``global_db`` holds the decision memory,
                      ``project_db`` the project).
    :type mainframe: Any

    :param concentric: The concentric to lay out.
    :type concentric: :class:`~harness_designer.database.project_db.pjt_concentric.PJTConcentric`

    :param asker: How to ask the user: ``asker(title, text, options, default)``
                  returns ``(index, reason)`` or ``None``.
    :type asker: Callable

    :returns: ``True`` when a layout was written, ``False`` when there was nothing
              to lay out or the user cancelled.
    :rtype: bool

    :raises ValueError: When a wire has no outer diameter.
    """

    plan = plan_repack(mainframe, concentric)

    if plan is None:
        return False

    return complete_repack(mainframe, plan, asker)
