# © 2025-2026 Kevin G. Schlosser

"""Bundle diameter calculation -- shared by the 3D and peg-board views
(a bundle's own physical diameter is a single project fact, not a
per-view rendering choice, so both read it from here rather than each
deriving its own).

**The rule (user, 2026-10-01).** A bundle's diameter is the larger of
two things: the diameter its own wires actually need, and -- when
either of its ends is plugged into a transition branch -- that branch's
own catalog minimum hole size (``part.min_dia``; the bundle can never be
rendered thinner than a hole it has to pass through). When the
wire-driven diameter is ITSELF bigger than that floor, the bundle is not
squeezed down to fit -- instead the branch's own *project-level*
``diameter`` (the value it's actually set to right now, within its
catalog ``min_dia``/``max_dia`` range -- not the catalog range itself)
grows to meet the bundle: "If the diameter of the bundle [is] not able
to shrink down small enough to align with the smallest diameter of the
transition branch then the bundle diameter should be set to its
minimum and the transition branch[']s diameter should increase to meet
the minimum size of the bundle." This is symmetric, not a one-way
ratchet: :func:`effective_diameter` keeps every attached branch's own
``diameter`` equal to ``max(wire-driven diameter, branch's own
min_dia)`` every time it runs, so a branch that was previously grown by
a bigger bundle shrinks back down again once the wires no longer need
the room, same as it grows.

**Wire-driven diameter.** Uses the bundle's own concentric
(organized-twist) packing layer diameter when it has one -- an exact,
already-computed figure. Otherwise estimates an "unorganized packing"
diameter from the wires' own OD alone: the diameter of the circle whose
area equals the sum of the wires' own cross-sectional areas
(``sqrt(sum(od**2))`` -- the gap-free, perfect-packing minimum), scaled
up by :data:`Config.unorganized_pack_fudge_factor` to account for the
real gaps a loose, unorganized bundle of wires actually has (deferred by
the user, 2026-09-30/2026-10-01, until the branch-floor rule above was
ready; this is that formula).
"""

from typing import TYPE_CHECKING

import math

from .. import config as _config
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..database.project_db import pjt_bundle as _pjt_bundle
    from ..database.project_db import pjt_transition_branch as _pjt_transition_branch
    from ..objects import bundle as _bundle_obj


Config = _config.Config.bundle


@_check_types.do
def _wires_diameter(bundle_db_obj: "_pjt_bundle.PJTBundle") -> float | None:
    """
    Get the diameter that a bundle's own wires need.

    When the bundle has a concentric with at least one layer, the outermost
    layer's diameter is used. Otherwise the figure is the "unorganized packing"
    estimate: ``sqrt(sum(od ** 2))`` over the wires' outside diameters, scaled by
    ``Config.unorganized_pack_fudge_factor``.

    :param bundle_db_obj: Database row of the bundle.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The diameter in millimetres, or ``None`` if the bundle has no
              concentric layer and no wires. Such an empty (skeleton) bundle has
              no wire-driven floor, only whatever an attached branch's own minimum
              dictates (see :func:`effective_diameter`).
    :rtype: float | None
    """

    concentric = bundle_db_obj.concentric
    if concentric is not None:
        layers = concentric.layers
        if layers:
            return layers[-1].diameter

    wires = bundle_db_obj.wires
    if not wires:
        return None

    area_equivalent = math.sqrt(sum(wire.part.od_mm ** 2 for wire in wires))
    return area_equivalent * Config.unorganized_pack_fudge_factor


@_check_types.do
def wires_diameter(bundle_db_obj: "_pjt_bundle.PJTBundle") -> float | None:
    """
    Get the diameter in millimetres that a bundle's own wires need.

    The public form of :func:`_wires_diameter` for readers outside this module,
    such as the circuit solver, which needs the bundle's size and must not change
    anything: unlike :func:`effective_diameter`, this never grows a transition
    branch.

    :param bundle_db_obj: Database row of the bundle.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The diameter in millimetres, or ``None`` if the bundle has no
              concentric layer and no wires.
    :rtype: float | None
    """

    return _wires_diameter(bundle_db_obj)


@_check_types.do
def _attached_branches(
    bundle_db_obj: "_pjt_bundle.PJTBundle"
) -> list["_pjt_transition_branch.PJTTransitionBranch"]:
    """
    Find the transition branches a bundle's start and stop ends plug into.

    A bundle's trunk end can only ever attach to a transition, specifically one of
    its branches, and the bundle's start / stop point id then IS that branch's own
    3D point (the anchor model in BUNDLE_PLACEMENT.md). Matching on the point id
    finds the branch with no dependency on the weakref-based
    ``objects.bundle.Bundle.start_sibling`` / ``stop_sibling``, which live only in
    the object graph and are not always set.

    :param bundle_db_obj: Database row of the bundle.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The branch rows found, the start end's before the stop end's; empty
              when neither end is plugged into a transition.
    :rtype: list[PJTTransitionBranch]
    """

    branches_table = bundle_db_obj.table.db.pjt_transition_branches_table

    branches = []
    for point_id in (bundle_db_obj.start_position3d_id, bundle_db_obj.stop_position3d_id):
        if point_id is None:
            continue

        for row in branches_table.select('id', point3d_id=point_id):
            branches.append(branches_table[row[0]])

    return branches


@_check_types.do
def _wires_diameter_including(bundle_db_obj: "_pjt_bundle.PJTBundle", extra_od: float | None) -> float:
    """
    Estimate a bundle's diameter as if one more wire were in it.

    The same unorganized-packing area-sum estimate as :func:`_wires_diameter`, but
    with a wire of ``extra_od`` added to the wires really in the bundle.

    The unorganized formula is always used for this hypothetical total, even for a
    concentric-packed bundle: simulating a real concentric repack just to answer
    "would a new wire fit" is out of scope (concentric twisting is itself being
    redesigned project-wide, see BUNDLE_DESIGN.md and MEMORY.md "Wire bundle
    packing requirements"). The result is a deliberately conservative estimate for
    a fit CHECK, not the diameter the bundle is rendered at (see
    :func:`wire_fits_bundle`).

    :param bundle_db_obj: Database row of the bundle.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :param extra_od: Outside diameter of the hypothetical extra wire in
                     millimetres, or ``None`` to add no wire.
    :type extra_od: float | None

    :returns: The estimated diameter in millimetres, 0.0 when there is no wire at
              all.
    :rtype: float
    """

    ods = [wire.part.od_mm for wire in bundle_db_obj.wires]
    if extra_od is not None:
        ods.append(extra_od)

    if not ods:
        return 0.0

    area_equivalent = math.sqrt(sum(od ** 2 for od in ods))
    return area_equivalent * Config.unorganized_pack_fudge_factor


@_check_types.do
def wire_fits_bundle(wire_od: float, bundle_db_obj: "_pjt_bundle.PJTBundle") -> bool:
    """
    Check whether a wire can be routed into a bundle.

    The drag-and-drop eligibility check (BUNDLE_PLACEMENT.md section 12, user,
    2026-10-03). The ceiling is the bundle's own catalog ``part.max_dia``, further
    narrowed to the smallest ``part.max_dia`` of EVERY transition branch attached
    to either of the bundle's two ends (not just the end nearest the drop): a
    bundle whose far end is already plugged into a tight transition can refuse a
    wire even though the near end has plenty of room. The bundle's hypothetical
    packed diameter with the wire added (see :func:`_wires_diameter_including`)
    must stay within that ceiling.

    :param wire_od: Outside diameter of the wire in millimetres.
    :type wire_od: float

    :param bundle_db_obj: Database row of the bundle.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: ``True`` if the wire fits.
    :rtype: bool
    """

    ceiling = bundle_db_obj.part.max_dia
    for branch in _attached_branches(bundle_db_obj):
        ceiling = min(ceiling, branch.part.max_dia)

    return _wires_diameter_including(bundle_db_obj, wire_od) <= ceiling


@_check_types.do
def wire_fits_branch(wire_od: float, branch_db_obj: "_pjt_transition_branch.PJTTransitionBranch") -> bool:
    """
    Check whether a wire can be routed into a branch that has no bundle.

    The case of routing a wire directly into a transition branch
    (BUNDLE_PLACEMENT.md section 12). There is no existing bundle content to add
    the wire to, so only the branch's own catalog ``part.max_dia`` applies.

    :param wire_od: Outside diameter of the wire in millimetres.
    :type wire_od: float

    :param branch_db_obj: Database row of the transition branch.
    :type branch_db_obj: :class:`~harness_designer.database.project_db.pjt_transition_branch.PJTTransitionBranch`

    :returns: ``True`` if the wire fits.
    :rtype: bool
    """

    return wire_od <= branch_db_obj.part.max_dia


@_check_types.do
def effective_diameter(bundle_db_obj: "_pjt_bundle.PJTBundle") -> float:
    """
    Get the diameter a bundle is to be rendered at right now.

    See the module docstring for the rule. Calling this has a side effect: the
    ``diameter`` of every transition branch attached to the bundle is set to the
    result, so a branch grows when the wires need more room than its own minimum
    allows and shrinks back when they no longer do.

    A bundle with no wire-driven diameter takes the largest ``part.min_dia`` of its
    attached branches, or its own ``part.min_dia`` when nothing is attached.

    :param bundle_db_obj: Database row of the bundle.
    :type bundle_db_obj: :class:`~harness_designer.database.project_db.pjt_bundle.PJTBundle`

    :returns: The diameter in millimetres.
    :rtype: float
    """

    branches = _attached_branches(bundle_db_obj)
    branch_floor = max((branch.part.min_dia for branch in branches), default=0.0)

    wires_diameter = _wires_diameter(bundle_db_obj)
    if wires_diameter is None:
        diameter = branch_floor if branches else bundle_db_obj.part.min_dia
    else:
        diameter = max(wires_diameter, branch_floor)

    for branch in branches:
        if diameter != branch.diameter:
            branch.diameter = diameter

    return diameter


@_check_types.do
def refresh_diameter(bundle_obj: "_bundle_obj.Bundle") -> None:
    """
    Recompute a bundle's diameter in both the 3D and peg-board views.

    Call after anything that could change either the bundle's wire content or
    which branches it is attached to (a merge, a concentric repack, attaching or
    detaching a transition; see
    :meth:`~harness_designer.objects.bundle.Bundle.set_sibling`).

    Each view's own ``refresh_diameter()`` independently calls
    :func:`effective_diameter` (a harmless, idempotent re-run of the same
    branch-growth side effect) and recomputes its geometry. This mirrors the other
    view-pair refreshes in the codebase (e.g. ``refresh_waypoints()``), which have
    no single cross-view entry point either.

    :param bundle_obj: The bundle object whose views are refreshed.
    :type bundle_obj: :class:`~harness_designer.objects.bundle.Bundle`
    """

    bundle_obj.obj3d.refresh_diameter()
    bundle_obj.objpegboard.refresh_diameter()
