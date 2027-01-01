# © 2025-2026 Kevin G. Schlosser

"""Terminal-placement geometry helpers, reused by
``objects.objects_3d.terminal.Terminal.start_add``/``add_handlers.
editor_3d.terminal``/``add_handlers.editor_schematic.terminal`` (see
those modules for the actual interactive placement sessions, which
replaced this module's own former ``AddTerminalHandler``) and by
``objects.objects_3d.terminal.Terminal._set_model`` (repositioning once
a first-time model download completes -- see :func:`reposition_from_model`
at the bottom of this module).
"""

from typing import TYPE_CHECKING, Union as _Union

import os as _os
import re as _re
import statistics as _statistics
import numpy as np

from ..geometry import point as _point
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from ..database.global_db import terminal as _global_terminal
    from ..database.global_db import housing as _global_housing
    from ..database.global_db import model3d as _global_model3d
    from ..database.project_db import pjt_cavity as _pjt_cavity
    from ..database.project_db import pjt_terminal as _pjt_terminal


_BLADE_SIZE_TOKEN_RE = _re.compile(r'\d+\.\d+')

# Same directory objects.objects_3d.terminal.Terminal.__init__ builds its
# own _GENERIC_MODEL_PATH from (one level up here, since this module lives
# directly under harness_designer/ rather than harness_designer/objects/
# objects_3d/) -- used to recognize a shared generic-model stand-in so its
# own OBB is never mistaken for a specific terminal's real measured size.
_GENERIC_MODEL_PATH = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), '..', 'models'))


@_check_types.do
def _terminal_extent(part: "_global_terminal.Terminal",
                      pjt_cavity: _Union["_pjt_cavity.PJTCavity", None]) -> tuple[float, float]:
    """
    Return how far a terminal reaches in front of and behind its own origin.

    The values are the canonical-frame Z distances from the part's local origin
    (``position3d``, where a placed terminal's position ends up) to its front
    (mating side, +Z) and back (wire side, -Z) faces.

    They are not assumed to be symmetric, so ``front_z`` isn't necessarily
    ``-back_z``. A converted model's local origin isn't guaranteed to sit at its
    geometric center (it is wherever the author of the CAD file put it), so front
    and back are read directly off the OBB instead of being derived from one
    "length" split down the middle.

    The converted 3D model's measured extents are preferred. ``model3d.obb`` is
    the model's raw, un-rotated, un-translated OBB, and ``Base3D._set_model()``
    bakes ``model3d.angle3d``/``position3d`` into the OBB/AABB (and the packed
    vertex data) before using them for anything, so this mirrors that exact step.
    Once baked, canonical +Z is forward by definition (what the one-time
    ``PartOrientationDialog`` rotation exists to guarantee), so no per-part axis
    lookup (``forward_up``) is needed. Changing the OBB in place is safe: the
    ``model3d.obb`` getter returns a fresh array on every access.

    When no model is available yet (still downloading or unassigned) this falls
    back to a symmetric split of the terminal part's recorded length. With a
    cavity that is ``Terminal.effective_size``, which uses half the cavity's
    length when the terminal is missing any of its three measurements.

    :param part: The terminal global part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :param pjt_cavity: The cavity the terminal is in, or ``None`` for a terminal
                       that is not in a cavity.
    :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` | None

    :returns: ``(front_z, back_z)``.
    :rtype: tuple[float, float]
    """

    model3d = part.model3d
    if model3d is not None and model3d.obb is not None:
        obb = model3d.obb.astype(np.float64)
        obb @= model3d.angle3d
        obb += model3d.position3d

        z = obb[:, 2]
        return float(z.max()), float(z.min())

    if pjt_cavity is not None:
        _, _, length = part.effective_size(pjt_cavity.part)
    else:
        length = float(part.length)

    return length / 2.0, -length / 2.0


@_check_types.do
def _female_terminal_position(part: "_global_terminal.Terminal",
                               pjt_cavity: "_pjt_cavity.PJTCavity") -> tuple[float, float, float]:
    """
    Return the 3D position of a female terminal seated in a cavity.

    The FRONT of the terminal pin (not its center) lands on the cavity's front
    (mating side) face.

    A terminal is a rigid child of its cavity, exactly like a cavity is a rigid
    child of its housing (see
    ``database.project_db.pjt_cavity.PJTCavitiesTable.insert``, whose
    ``position3d = c_position3d @ h_angle3d + h_position3d`` rotates the LOCAL
    offset by the PARENT's angle, then translates by the PARENT's own already
    correct world position, never re-deriving the parent's position from further
    up the chain). This mirrors that one level down: the local Z offset, rotated
    by the cavity's world ``angle3d``, translated by the cavity's world
    ``position3d``. The cavity (not the housing) is confirmed to be the right
    parent by ``PJTHousing._update_angle3d``, which moves a cavity's terminal
    rigidly with it on every housing move or rotate and sets the terminal's
    ``angle3d`` to mirror the cavity's. The rest of the system already treats
    "terminal rides rigidly with its cavity" as the invariant, and this
    initial-placement formula matches it.

    Sign note: this is the CAVITY's own local Z, not the terminal part-model
    convention. ``Cavity3D.apply_analysis`` builds a cavity's OBB with local +Z
    along the terminal surface's outward normal (corners 4-7, the terminal/forward
    face, sit at +length/2), so a cavity's front (mating) face is
    ``+cav_length/2`` and its back (wire side) face ``-cav_length/2``. A terminal
    given the cavity's ``angle3d`` (``set_angle_from_cavity``) shares that same
    +Z-is-forward frame.

    :param part: The terminal global part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :param pjt_cavity: The cavity the terminal sits in.
    :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

    :returns: The ``(x, y, z)`` world position.
    :rtype: tuple[float, float, float]
    """

    cav_length = float(pjt_cavity.part.length)
    front_z, _ = _terminal_extent(part, pjt_cavity)

    z_offset = cav_length / 2.0 - front_z

    pos = _point.Point(0.0, 0.0, z_offset)
    pos @= pjt_cavity.angle3d
    pos += pjt_cavity.position3d

    return pos.as_float


@_check_types.do
def _male_terminal_position(part: "_global_terminal.Terminal",
                             pjt_cavity: "_pjt_cavity.PJTCavity") -> tuple[float, float, float]:
    """
    Return the 3D position of a male terminal seated in a cavity.

    The point one third of the pin's length back from its front face lands on the
    cavity's front (mating side) face. See :func:`_female_terminal_position` for
    the parent/child and sign conventions.

    :param part: The terminal global part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :param pjt_cavity: The cavity the terminal sits in.
    :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

    :returns: The ``(x, y, z)`` world position.
    :rtype: tuple[float, float, float]
    """

    cav_length = float(pjt_cavity.part.length)
    front_z, back_z = _terminal_extent(part, pjt_cavity)
    length = front_z - back_z

    z_offset = cav_length / 2.0 - front_z + length / 3.0

    pos = _point.Point(0.0, 0.0, z_offset)
    pos @= pjt_cavity.angle3d
    pos += pjt_cavity.position3d

    return pos.as_float


@_check_types.do
def _female_terminal_position_pegboard(part: "_global_terminal.Terminal",
                                        pjt_cavity: "_pjt_cavity.PJTCavity") -> tuple[float, float, float]:
    """
    Return the peg board position of a female terminal seated in a cavity.

    The peg board equivalent of :func:`_female_terminal_position`. It uses the
    same local Z offset (:func:`_terminal_extent` measures the terminal part's own
    canonical-frame geometry, which has nothing to do with the view it is placed
    in), rotated and translated by the cavity's ``angle_pegboard`` and
    ``position_pegboard``.

    :param part: The terminal global part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :param pjt_cavity: The cavity the terminal sits in.
    :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

    :returns: The ``(x, y, z)`` peg board position.
    :rtype: tuple[float, float, float]
    """

    cav_length = float(pjt_cavity.part.length)
    front_z, _ = _terminal_extent(part, pjt_cavity)

    z_offset = cav_length / 2.0 - front_z

    pos = _point.Point(0.0, 0.0, z_offset)
    pos @= pjt_cavity.angle_pegboard
    pos += pjt_cavity.position_pegboard

    return pos.as_float


@_check_types.do
def _male_terminal_position_pegboard(part: "_global_terminal.Terminal",
                                      pjt_cavity: "_pjt_cavity.PJTCavity") -> tuple[float, float, float]:
    """
    Return the peg board position of a male terminal seated in a cavity.

    The peg board equivalent of :func:`_male_terminal_position`, see
    :func:`_female_terminal_position_pegboard`.

    :param part: The terminal global part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :param pjt_cavity: The cavity the terminal sits in.
    :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

    :returns: The ``(x, y, z)`` peg board position.
    :rtype: tuple[float, float, float]
    """

    cav_length = float(pjt_cavity.part.length)
    front_z, back_z = _terminal_extent(part, pjt_cavity)
    length = front_z - back_z

    z_offset = cav_length / 2.0 - front_z + length / 3.0

    pos = _point.Point(0.0, 0.0, z_offset)
    pos @= pjt_cavity.angle_pegboard
    pos += pjt_cavity.position_pegboard

    return pos.as_float


@_check_types.do
def free_end_direction(end_point: _point.Point, neighbor_point: _point.Point) -> tuple[float, float, float]:
    """
    Return the way a terminal crimped onto a free wire end faces.

    This is the unit vector from the next point in along the wire's path toward the
    wire's free end, so the terminal's +Z (front) points away from the wire.

    :param end_point: The wire's free end.
    :type end_point: :class:`~harness_designer.geometry.point.Point`

    :param neighbor_point: The next point in along the wire's path.
    :type neighbor_point: :class:`~harness_designer.geometry.point.Point`

    :returns: The unit vector, or ``(0.0, 0.0, 1.0)`` when the two points
              coincide.
    :rtype: tuple[float, float, float]
    """

    ex, ey, ez = end_point.as_float
    nx, ny, nz = neighbor_point.as_float

    dx, dy, dz = ex - nx, ey - ny, ez - nz
    length = float(np.linalg.norm((dx, dy, dz)))

    if length < 1e-8:
        return 0.0, 0.0, 1.0

    return dx / length, dy / length, dz / length


@_check_types.do
def free_end_position(part: "_global_terminal.Terminal", end_point: _point.Point,
                      direction: tuple[float, float, float]) -> tuple[float, float, float]:
    """
    Return the position for a terminal crimped onto a free wire end.

    For a terminal that is not in a cavity: the center of its back (wire side)
    face lands on the wire end and its front faces *direction*. The terminal's
    angle must already be the rotation of +Z onto *direction*.

    :param part: The terminal global part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :param end_point: The wire's free end.
    :type end_point: :class:`~harness_designer.geometry.point.Point`

    :param direction: Unit vector the terminal faces, see
                      :func:`free_end_direction`.
    :type direction: tuple[float, float, float]

    :returns: The ``(x, y, z)`` position of the terminal.
    :rtype: tuple[float, float, float]
    """

    _, back_z = _terminal_extent(part, None)

    x, y, z = end_point.as_float
    dx, dy, dz = direction

    return x - dx * back_z, y - dy * back_z, z - dz * back_z


@_check_types.do
def _resolve_is_male(part: "_global_terminal.Terminal",
                      g_housing: _Union["_global_housing.Housing", None] = None) -> bool:
    """
    Decide whether a terminal is to be positioned and treated as male.

    The terminal part's own gender wins, then the housing's gender (when one is
    given), and otherwise the terminal is male, so that a missing gender is
    visually obvious rather than silently guessed.

    :param part: The terminal global part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :param g_housing: The housing global part to take the gender from.
    :type g_housing: :class:`~harness_designer.database.global_db.housing.Housing` | None

    :returns: ``True`` for male.
    :rtype: bool
    """

    term_gender = (part.gender.name or '').strip().lower()
    if term_gender in ('male', 'female'):
        return term_gender == 'male'

    if g_housing is not None:
        housing_gender = (g_housing.gender.name or '').strip().lower()
        if housing_gender in ('male', 'female'):
            return housing_gender == 'male'

    return True


@_check_types.do
def reposition_from_model(pjt_terminal: "_pjt_terminal.PJTTerminal") -> None:
    """
    Recompute a terminal's position now that its 3D model is available.

    Both ``position3d`` and ``position_pegboard`` are updated, after the model
    finished converting for the first time, or was only just assigned by
    ``objects.objects_3d.terminal.Terminal.__init__`` after the initial placement
    had already been computed.

    The initial placement (``objects.objects_3d.terminal.Terminal.start_add``)
    fell back to ``Terminal.effective_size`` / the terminal's catalog dimensions
    since no model was available yet, which can be a meaningfully different size
    from the real, converted model. ``Terminal._set_model`` calls this only the
    first time a terminal's model finishes downloading, never on a later reload,
    where the model is already cached and the position is already correct (and
    possibly adjusted by the user since).

    A terminal that is not in a cavity is one crimped onto a free wire end (see
    :func:`free_end_position`): its wire-side points stay where they are and the
    body is moved to match the real model's extent, in each view that has a wire
    point.

    :param pjt_terminal: The terminal's project database row.
    :type pjt_terminal: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`
    """

    pjt_cavity = pjt_terminal.cavity
    part = pjt_terminal.part

    if pjt_cavity is None:
        # Crimped onto a free wire end (see free_end_position): keep the
        # back face where it already is (the terminal's own wire_position
        # points, which don't move with position3d/position_pegboard) and
        # re-derive where the body sits from the real model's extent.
        _, back_z = _terminal_extent(part, None)

        if pjt_terminal.wire_position3d_id_raw is not None:
            pos = _point.Point(0.0, 0.0, -back_z)
            pos @= pjt_terminal.angle3d
            pos += pjt_terminal.wire_position3d

            position = pjt_terminal.position3d
            position += pos - position

        if pjt_terminal.wire_position_pegboard_id_raw is not None:
            pos = _point.Point(0.0, 0.0, -back_z)
            pos @= pjt_terminal.angle_pegboard
            pos += pjt_terminal.wire_position_pegboard

            position = pjt_terminal.position_pegboard
            position += pos - position

        return

    is_male = _resolve_is_male(part, pjt_cavity.housing.part)

    if is_male:
        x, y, z = _male_terminal_position(part, pjt_cavity)
        px, py, pz = _male_terminal_position_pegboard(part, pjt_cavity)
    else:
        x, y, z = _female_terminal_position(part, pjt_cavity)
        px, py, pz = _female_terminal_position_pegboard(part, pjt_cavity)

    # moved in place so the change is saved and drawn: leaving a with point: block fires no callbacks
    position = pjt_terminal.position3d
    position += _point.Point(x, y, z) - position

    pegboard_position = pjt_terminal.position_pegboard
    pegboard_position += _point.Point(px, py, pz) - pegboard_position


@_check_types.do
def _is_generic_model(model3d: "_global_model3d.Model3D") -> bool:
    """
    Test whether a model is one of the shared generic terminal stand-ins.

    ``objects.objects_3d.terminal.Terminal.__init__`` assigns these to a terminal
    that has no manufacturer model of its own (for example ``'generic terminal
    male 2.8.stp'`` or ``'deutsch terminal male solid.stl'``).

    That assignment writes straight to the part's ``model3d_id``, the same as a
    real per-part model download would, so a later ``part.model3d`` lookup can't
    otherwise tell the two apart. It matters because ``Models3DTable.insert``
    gets-or-creates by file path (see its docstring): every terminal that ever
    fell back to the same stand-in shares the EXACT SAME ``Model3D`` row and
    therefore the same measured OBB and size. Treating that as one terminal's real
    dimensions would be wrong, not just imprecise, since it is sized however the
    generic file's author happened to model it.

    :param model3d: The model database row.
    :type model3d: :class:`~harness_designer.database.global_db.model3d.Model3D`

    :returns: ``True`` when the model file is directly in the application's
              generic model folder.
    :rtype: bool
    """

    path = model3d.path
    if not path:
        return False

    return _os.path.dirname(_os.path.abspath(path)) == _GENERIC_MODEL_PATH


@_check_types.do
def _extract_blade_size_from_description(description: str | None) -> float | None:
    """
    Guess a terminal's blade size from the start of its description.

    For a terminal catalog row that was never given a blade size. It is a decimal
    number (it must contain a ``.``, as a bare integer is never a blade size in
    this catalog) found in the FIRST TWO whitespace, comma or parenthesis
    delimited tokens of the description, within a plausible blade size range (0.1
    to 15.0 mm).

    Checked against every terminal that already had a real blade size (2026-08-26,
    by manufacturer): Aptiv (927/969, 95.7%) and Bosch (63/64, 98.4%) lead their
    descriptions with the terminal size (for example ``'1.2 Female CTS Locking
    Lance SN Terminal...'`` or ``'SICMA 2.8 Female Clean Body...'``) and this
    extracts it almost perfectly (the one Aptiv "miss" was 6.3 against a stored
    6.35, a rounding difference). TE Connectivity and AMP (about 87% of the whole
    catalog) lead with the plating or contact type instead (for example ``'Gold
    (Au), Pin Contact, ...'``) and this returned ``None`` for every one of their
    roughly 1500 entries checked, with no false positives: their occasional bare
    leading numbers (MIL-spec "Contact Size" codes like 16 or 20, not physical
    sizes) are excluded by requiring a decimal point.

    :param description: The part's description text.
    :type description: str | None

    :returns: The blade size in mm, or ``None`` if none was found.
    :rtype: float | None
    """

    if not description:
        return None

    tokens = _re.split(r'[\s,()]+', description.strip())[:2]

    for token in tokens:
        if _BLADE_SIZE_TOKEN_RE.fullmatch(token):
            value = float(token)
            if 0.1 <= value <= 15.0:
                return value

    return None


@_check_types.do
def estimate_dimensions(mainframe: "_ui.MainFrame",
                         part: "_global_terminal.Terminal") -> tuple[dict, dict]:
    """
    Estimate the missing dimensions of a catalog terminal.

    These only drive the placeholder shape shown until a real or generic 3D model
    replaces it (``objects.objects_3d.terminal.Terminal.__init__``/
    ``_set_model``). Nothing downstream depends on them for real geometry.

    The two results go to ``ui.dialogs.dimensions_dialog.ensure_dimensions``.
    Each is a dict that may hold the keys ``'width'``, ``'height'`` and
    ``'length'``:

    * estimates: Values from data already trusted, applied silently without the
                 user having to look at them.
    * suggested: A blade size only *guessed* from the free-text description by
                 :func:`_extract_blade_size_from_description`. It pre-fills the
                 width and height fields, but the dialog is always shown for it so
                 the user can accept or correct it.

    The terminal's own converted 3D model takes priority over everything else
    (``model3d.size`` is ``(0, 0, 0)`` for a model that hasn't finished
    converting, and a generic stand-in model is ignored). A model still converting
    is treated the same as no model on purpose: this only runs once, at add time,
    and ``Terminal._set_model`` corrects the size when the conversion finishes.

    Width and height otherwise come from the terminal's recorded blade size
    (checked against the catalog 2026-08-26: of 201 terminals with a complete
    blade size, length, width and height, 192 (95.5%) already had width == height
    == blade size, which is the existing convention for this catalog rather than a
    physical law), and beyond that from the guessed value.

    Length comes from 3/4 of the length of a cavity already in the current project
    that this terminal is compatible with (see
    ``database.global_db.cavity.Cavity.compat_terminals``), the median across all
    such cavities. It is deliberately NOT derived from a catalog-wide
    length/blade size ratio: that spans two orders of magnitude (2.0 to 32.2 even
    in the 9 rows where width and height were really measured), so no single ratio
    can be trusted. A cavity the terminal will actually sit in is real context,
    and length only drives the placeholder's display size.

    :param mainframe: The application main frame, used to reach the project's
                      cavities.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param part: The terminal global part that is missing dimensions.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :returns: ``(estimates, suggested)``.
    :rtype: tuple[dict, dict]
    """

    estimates = {}
    suggested = {}

    model3d = part.model3d
    if model3d is not None and not _is_generic_model(model3d):
        model_width, model_height, model_length = model3d.size
        if model_width > 0.0 and model_height > 0.0 and model_length > 0.0:
            estimates['width'] = model_width
            estimates['height'] = model_height
            estimates['length'] = model_length
            return estimates, suggested

    blade_size = part.blade_size
    if blade_size:
        estimates['width'] = blade_size
        estimates['height'] = blade_size
    elif part.width <= 0.0 or part.height <= 0.0:
        guessed_blade_size = _extract_blade_size_from_description(part.description)
        if guessed_blade_size:
            suggested['width'] = guessed_blade_size
            suggested['height'] = guessed_blade_size

    part_number = part.part_number
    lengths = []

    for cavity in mainframe.project.cavities:
        g_cavity = cavity.db_obj.part
        if any(t.part_number == part_number for t in g_cavity.compat_terminals):
            lengths.append(float(g_cavity.length) * 0.75)

    if lengths:
        estimates['length'] = _statistics.median(lengths)

    return estimates, suggested

