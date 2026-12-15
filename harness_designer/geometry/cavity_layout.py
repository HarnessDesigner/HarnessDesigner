# © 2025-2026 Kevin G. Schlosser

"""Pure cavity-slot stacking math for a housing's schematic (2D) view.

:func:`compute_housing_cavity_geometry` is the single entry point --
``database/project_db/pjt_housing.py``'s ``PJTHousingsTable.insert``
(fresh cavity rows, names already known) and ``PJTHousing.
cavity_geometry`` (an existing housing loaded from a project) both just
hand it their own cavity names and get back one :class:`CavityGeometry`
per cavity, so the two can never independently drift apart the way they
did before this module existed: the insert-time copy once had its
local X/Z axes swapped relative to the live schematic layout's own
convention, a different (wrong) pin-edge constant, and a missing "+1"
padding term.

Convention (matches ``objects_schematic/housing.py``'s ``Housing`` --
local X = text/width axis, local Z = cavity/height axis; this housing's
own local frame is centered on (0, 0, 0), UP is the NEGATIVE-Z
direction (the schematic editor's own camera renders Z- up, Z+ down --
see ``gl.canvas_schematic.canvas.Canvas._set_view``) -- cavity slots
stack top-to-bottom in ascending natural-sort-by-name order, the first
name at the most-negative Z): a cavity's own anchor is its own slot's
horizontal CENTER (not the pin edge itself -- the cavity band spans
from the housing's own physical left edge, ``-housing_width / 2``,
inward by ``cavity_width``, so the center sits at
``-cavity_width / 2``). The rendered housing rectangle is exactly
``housing_width`` wide, flush with the pin edge on the left.

All the stacking math below is still worked out in the OLD
"Z+ is up" sense internally (kept as-is so the stacking order/spacing
logic doesn't need re-deriving) -- every local Z value is negated once,
at the point it's written into a returned position, to land in the
NEGATIVE-Z-is-up frame the schematic camera actually renders (confirmed
2026-09-11, Kevin).
"""

from typing import NamedTuple

from ..shapes import text as _text
from .. import config as _config
from .. import utils as _utils
from .. import ocp_ops as _ocp_ops
from .. import check_types as _check_types


Config = _config.Config


class CavityStackGeometry(NamedTuple):
    """
    Size figures of a housing's cavity stack in the schematic.

    * cavity_height: Height of one cavity slot.
    * cavity_width: Width of a cavity band, half of the housing width.
    * cavity_extent: Length of the whole stack, one slot more than the number of
                     cavities to leave padding at both ends.
    * housing_width: Configured width of the housing rectangle.
    * font_height: Height of the terminal name text.
    * text_padding: Padding derived from the text height.
    """

    cavity_height: float
    cavity_width: float
    cavity_extent: float
    housing_width: float
    font_height: float
    text_padding: float


@_check_types.do
def compute_stack_geometry(num_cavities: int) -> CavityStackGeometry:
    """
    Derive a housing's per-cavity slot height and stack and text extents.

    The sizes follow from the configured terminal font size and housing width. Used
    on its own by ``objects_schematic/housing.py``'s ``Housing._recompute`` for the
    housing rectangle: unlike per-cavity geometry (see
    :func:`compute_housing_cavity_geometry`), none of this depends on any cavity's
    name.

    :param num_cavities: How many cavity slots the housing stacks.
    :type num_cavities: int

    :returns: The stack's size figures.
    :rtype: :class:`CavityStackGeometry`
    """

    housing_width = Config.editor_schematic.object_sizes.housing.width

    terminal_font_height = (
        _text.CHARACTER_HEIGHT * Config.editor_schematic.object_sizes.terminal.name_font_size)

    padding = terminal_font_height * 0.2
    cavity_height = terminal_font_height + (padding * 3.0)
    cavity_width = housing_width / 2.0

    # +1 accounts for padding applying to both ends of the vertical
    # cavity stack, not just between adjacent cavities.
    cavity_extent = cavity_height * (num_cavities + 1)

    return CavityStackGeometry(cavity_height, cavity_width, cavity_extent,
                               housing_width, terminal_font_height, padding)


class CavityGeometry(NamedTuple):
    """
    Precomputed schematic geometry of one cavity, in housing-local coordinates.

    All positions are ``(x, z)`` before the housing's rotation and translation. See
    :func:`compute_housing_cavity_geometry` for what each position means.

    * name: The cavity's name.
    * text: The measured name label; it makes its VBO on first render.
    * original_index: The cavity's position in the list of names passed in.
    * position: Center of the cavity's slot.
    * name_position: Center of the name label.
    * bracket_position: Render anchor of a seated terminal's "(" bracket.
    * bracket_font_size: Font size the "(" must be built at.
    * cylinder_start: Start of the wire-stub cylinder.
    * cylinder_stop: End of the wire-stub cylinder.
    * cavity_height: Height of one cavity slot.
    * cavity_width: Width of the cavity band.
    * term_text_height: Slot height less the padding on both sides.
    * term_text_width: Cavity width less the padding on both sides.
    * text_padding: Padding derived from the text height.
    """

    name: str
    text: _text.Text
    original_index: int
    position: tuple[float, float]
    name_position: tuple[float, float]
    bracket_position: tuple[float, float]
    bracket_font_size: float
    cylinder_start: tuple[float, float]
    cylinder_stop: tuple[float, float]
    cavity_height: float
    cavity_width: float
    term_text_height: float
    term_text_width: float
    text_padding: float

    @_check_types.do
    def point_at_180(self, point: tuple[float, float]) -> tuple[float, float]:
        """
        Return where a point of this cavity lands at a 180 degree housing rotation.

        Applies to anything laid out inside the slot (name anchor, bracket, cylinder
        start and stop), relative to the housing's center. A plain rotation is right for
        the slot itself (cavity 1 goes from the top to the bottom, on the opposite side)
        and for X, but wrong for what is inside the slot: the flat glyphs are always
        drawn upright, so the cavity name has to stay above its own bracket, and a plain
        rotation would put it below. So X comes from the rotation and Z keeps the point's
        own offset from its slot center, riding on the rotated slot instead of being
        flipped with it.

        This equals rotating a copy of every point and then putting the original Z
        offsets back onto the rotated slots in reverse order, without needing the other
        cavities.

        :param point: Housing-local ``(x, z)`` of the point.
        :type point: tuple[float, float]

        :returns: The ``(x, z)`` after the 180 degree rotation.
        :rtype: tuple[float, float]
        """

        return -point[0], point[1] - (2.0 * self.position[1])

    @_check_types.do
    def z_shift_at_180(self, point_z: float) -> float:
        """
        Return the Z correction for a point that was already rotated 180 degrees.

        This is how far the point has to move in Z to be where :meth:`point_at_180` puts
        it. It serves points stored already rotated (a cavity's or terminal's own
        ``position2d``). It is also its own undo: subtract it before rotating away from
        180 again.

        :param point_z: Housing-local Z of the point, already rotated 180 degrees about
                        the housing's center.
        :type point_z: float

        :returns: The distance to add to Z.
        :rtype: float
        """

        return 2.0 * (point_z - self.position[1])


@_check_types.do
def is_180(degrees: float) -> bool:
    """
    Tell whether a housing angle is the 180 degree special case.

    See :meth:`CavityGeometry.point_at_180`.

    :param degrees: The housing's ``angle2d.y``.
    :type degrees: float

    :returns: ``True`` when the angle rounds to 180 modulo 360.
    :rtype: bool
    """

    return round(abs(degrees)) % 360 == 180


@_check_types.do
def compute_housing_cavity_geometry(
    cavity_names: list[str]
) -> list[CavityGeometry]:

    """
    Compute the complete schematic geometry of every cavity of a housing.

    The names may be given in any order. The vertical stack position of each cavity,
    top to bottom, follows the natural sort of the names and is worked out here, so
    callers never pre-sort. The result is in the original order (``result[i]``
    belongs to ``cavity_names[i]``), so a caller with a parallel list of cavity rows
    or ids can zip the two directly; each entry also carries its ``name`` and
    ``original_index``.

    Everything here is knowable as soon as a cavity row exists, even before a
    terminal is seated in it, except a seated terminal's own name text (its
    shrink-to-fit font size depends on the terminal part's name), which
    ``objects_schematic/terminal.py``'s ``Terminal._rebuild_geometry`` still
    computes. Because of that, ``PJTHousingsTable.insert`` and
    ``PJTHousing.cavity_geometry`` can cache all of it up front, one batched pass per
    housing. No GL context is needed: the text is only measured.

    The results are housing-local and unrotated; callers rotate them by the
    housing's ``angle2d`` and translate them by its ``position2d`` to get world
    values (see ``PJTHousingsTable.insert`` and
    ``objects_schematic/terminal.py``'s ``Terminal.__init__``).

    What the positions of each :class:`CavityGeometry` mean:

    * position: The cavity's anchor, its slot's center on both axes; persisted as
                ``PJTCavity.position2d``.
    * name_position: Center of the name label. Names render entirely outside the
                     housing on the pin-edge side, placed so the label's right edge
                     lands just in front of where a seated terminal's "(" renders.
                     The room is reserved whether or not a terminal is seated, so a
                     name never moves when one is added or removed.
    * bracket_position: Render anchor of a seated terminal's "(" bracket. It is at
                        the same pin edge less padding as the name's right edge.
    * bracket_font_size: Font size at which ``Terminal._rebuild_geometry`` has to
                         build its "(" text to match this geometry.
    * cylinder_start: Start of the wire-stub cylinder, just inside the bracket's left
                      edge.
    * cylinder_stop: End of the stub, twice the widest cavity name's width further
                     left than this cavity's own name center.

    :param cavity_names: The names of the housing's cavities.
    :type cavity_names: list[str]

    :returns: One entry per name, in the order given.
    :rtype: list[:class:`CavityGeometry`]
    """

    n = len(cavity_names)
    stack_geometry = compute_stack_geometry(n)

    cavity_font_size = Config.editor_schematic.object_sizes.cavity.name_font_size
    pin_edge_padding = stack_geometry.text_padding

    # Reserved space for a terminal's own "(" bracket, present or not --
    # the "(" fills whatever vertical space a cavity's own (unshrunk)
    # name text doesn't use within one slot. Same formula
    # objects_schematic/terminal.py's own Terminal._rebuild_geometry
    # used to derive its real bracket's own font size before this
    # module took over computing it -- must stay in sync.
    cavity_char_height = _text.CHARACTER_HEIGHT * cavity_font_size
    remaining_height = abs(stack_geometry.cavity_height - cavity_char_height)
    bracket_font_size = remaining_height / _text.CHARACTER_HEIGHT * 1.30
    # Every Text made here is only measured: the database layer calls this with
    # no GL context, so none of them makes a VBO (measure_only). The name labels
    # are kept in the geometry and drawn later, and make theirs on first render.
    par = _text.Text(
        '(', bracket_font_size, _ocp_ops.FontStyle.REGULAR,
        local_tilt=_text.TOP_DOWN_TILT, measure_only=True)

    par_width = par.width
    par_height = par.height

    pin_local_x = -(stack_geometry.housing_width / 2.0)
    bracket_right_x = pin_local_x - pin_edge_padding
    bracket_left_x = bracket_right_x - par_width

    cavity_x = -(stack_geometry.cavity_width / 2.0)
    term_width = (stack_geometry.cavity_width -
                  (stack_geometry.text_padding * 2.0))

    term_height = (stack_geometry.cavity_height -
                   (stack_geometry.text_padding * 2.0))

    # Measure every cavity's own name label once, in ORIGINAL order, so
    # results[i] below lines up with cavity_names[i] directly.
    # center_anchor=True -- local (0, 0, 0) is this block's own CENTER,
    # matching name_position/name_center_x/name_center_z below (the
    # CENTER of the text block, not its bottom-left-of-widest-line
    # corner) -- objects_schematic/cavity.py's Cavity has no render()
    # override, so this Text's own local origin IS what self._position
    # (== name_position, rotated/translated to world) renders at
    # directly; without center_anchor here, that position would land at
    # the wrong corner of the glyph mesh instead of its center, same
    # reasoning as objects_schematic/terminal.py's own name Text.
    measured = [
        _text.Text(name, cavity_font_size, _ocp_ops.FontStyle.REGULAR,
                   local_tilt=_text.TOP_DOWN_TILT, center_anchor=True,
                   measure_only=True)
        for name in cavity_names
    ]
    max_cavity_name_width = max((t.width for t in measured), default=0.0)

    # Natural-sort by name to determine each cavity's own vertical
    # STACK position -- ordering handled entirely here (see the
    # docstring above) rather than requiring every caller to pre-sort.
    stack_order = sorted(
        range(n), key=lambda i: _utils.natural_sort_key(cavity_names[i]))

    half_cavity_extent = stack_geometry.cavity_extent / 2.0

    results: list[CavityGeometry | None] = [None] * n

    cavity_z = half_cavity_extent

    for stack_index, original_index in enumerate(stack_order):
        name = cavity_names[original_index]
        text = measured[original_index]
        name_width = measured[original_index].width
        name_height = measured[original_index].height

        cavity_z -= stack_geometry.cavity_height

        slot_top = cavity_z + (stack_geometry.cavity_height / 2.0)

        name_center_x = bracket_left_x - pin_edge_padding - (name_width / 2.0)

        # The name's own center sits half its own height BELOW the
        # slot's own top edge, so its own top edge lands exactly on it.
        name_center_z = slot_top - (name_height / 2.0)

        # bracket_position/cylinder_start/cylinder_stop and the
        # position/name_position tuples below all negate their Z
        # component at this final point of use -- see the module docstring
        # ("UP is the NEGATIVE-Z direction"). Every Z value computed above
        # this point (cavity_z, slot_top, name_center_z, bracket_bottom_z,
        # bracket_z) is still in the OLD "Z+ is up" sense; negating each one
        # only once it's written into a returned value keeps the stacking
        # math above unchanged while landing in the correct frame.

        # Starts exactly at the cavity name's own baseline (rendered
        # below it, i.e. further DOWN -- more negative Z in the OLD
        # "Z+ is up" sense used above, before the final negation), extends
        # down by its own full height.
        bracket_bottom_z = (cavity_z -
                            (stack_geometry.cavity_height / 2.0) +
                            stack_geometry.text_padding)

        bracket_z = bracket_bottom_z + (par_height / 2.0)
        bracket_position = (bracket_left_x + (par_width / 4.0), -bracket_z)

        cylinder_z = -(bracket_z - (stack_geometry.text_padding * 1.3))

        cylinder_start = (
            bracket_left_x + (stack_geometry.text_padding * 0.40), cylinder_z)

        # measured from the widest name, not this one, so every stub is the same length
        cylinder_stop = (
            bracket_left_x - pin_edge_padding - (max_cavity_name_width * 2.5), cylinder_z)

        cavity_position = (cavity_x, -cavity_z)
        name_center = (name_center_x, -name_center_z)

        results[original_index] = CavityGeometry(
            name, text, original_index, cavity_position, name_center,
            bracket_position, bracket_font_size, cylinder_start, cylinder_stop,
            stack_geometry.cavity_height, stack_geometry.cavity_width,
            term_height, term_width, stack_geometry.text_padding)

    return results
