# © 2025-2026 Kevin G. Schlosser

"""
Snap compatibility checks and snap hit resolution and commit for wires.

Shared, view agnostic helpers used by the wire placement sessions
(:mod:`~harness_designer.add_handlers.editor_3d.wire`,
:mod:`~harness_designer.add_handlers.editor_pegboard.wire` and
:mod:`~harness_designer.add_handlers.editor_schematic.wire`) and by the drag
flow (:mod:`~harness_designer.handlers.wire_drag_base`):

* :class:`SnapOverlay`: floating, click-through message label shown near the
  cursor while hovering or dragging onto a snap target.
* :func:`check_terminal_compat`, :func:`check_splice_compat`,
  :func:`capacity_warning` and :func:`_awg_fits`: whether a wire part may
  connect to a given terminal or splice, and any non-blocking capacity warning
  to show for it.
* :func:`resolve_picked` and :func:`get_snap_info`: turn a snap probe pick (see
  :mod:`~harness_designer.handlers.snap_probe_set`) back into the real
  ``Terminal``, ``Splice`` or ``(Wire, end point)`` it stands in for.
* :func:`snap_point` and :func:`commit_snap`: the live position a resolved snap
  target sits at, and making the real connection once the drag or placement is
  finished on it.

None of this is per view. Every helper works on an already resolved target
object, never on a view accessor, so it is safe to import from anywhere. The
one per-view thing, which points the probes are built at, lives in the abstract
``SnapProbeSet`` of :mod:`~harness_designer.handlers.snap_probe_set` and its
per-editor subclasses
(:class:`~harness_designer.drag_handlers.editor_3d.wire_snap.SnapProbeSet`,
:class:`~harness_designer.drag_handlers.editor_pegboard.wire_snap.SnapProbeSet`),
kept in their own modules so that code needing only these helpers does not have
to import the probe building class (confirmed 2026-09-13).
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtWidgets
from PySide6 import QtCore

from ..objects import wire_layout as _wire_layout
from ..database.project_db import pseudo_wire_layout as _pseudo_wire_layout
from ..geometry import point as _point
from ..wire_routing import reroute as _wire_reroute
from . import wire_circuit as _wire_circuit
from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import objects as _objects
    from ..database.global_db import terminal as _global_terminal
    from ..database.global_db import splice as _global_splice
    from .. import ui as _ui
    from ..objects import wire as _wire
    from ..objects import terminal as _terminal
    from ..objects import splice as _splice
    from ..database.global_db import wire as _global_wire


class SnapOverlay(QtWidgets.QLabel):
    """
    Floating, click-through message label shown near the cursor.

    It carries a snap target's compatibility message, which is either a hard block
    (red, for example a genuine crimp range mismatch) or a non-blocking capacity
    warning (amber, the combined cross-section of the wires already there plus the
    one being placed or dragged exceeds the terminal's or splice's maximum). See
    :func:`check_terminal_compat` and :func:`check_splice_compat` for why the
    capacity check never blocks: only the upper bound is checked, and only as a
    heads-up. A future design rules checker is the place to enforce it.

    It needs no user action to dismiss. The caller moves it with the cursor while
    the message applies and hides it once it no longer does (the target changes,
    the mouse moves off it, or the connection is made).
    """

    _BLOCK_STYLE = (
        'background-color: rgba(180,0,0,200); color: white;'
        ' padding: 4px 6px; border-radius: 3px;')
    _WARNING_STYLE = (
        'background-color: rgba(180,120,0,200); color: white;'
        ' padding: 4px 6px; border-radius: 3px;')

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None):
        """
        Create the hidden overlay label, ignoring mouse events.

        :param parent: Widget the label is shown on, normally the editor's canvas.
        :type parent: :class:`~PySide6.QtWidgets.QWidget` | None
        """

        super().__init__(parent)
        self.setStyleSheet(self._BLOCK_STYLE)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.hide()

    @_check_types.do
    def show_message(self, mouse_pos: _point.Point, text: str, blocking: bool = True) -> None:
        """
        Show a message just below and to the right of the mouse.

        :param mouse_pos: Mouse position in the parent widget's coordinates.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param text: Message to show.
        :type text: str

        :param blocking: ``True`` draws it red (the connection is refused), ``False``
                         amber (a warning only).
        :type blocking: bool
        """

        self.setStyleSheet(self._BLOCK_STYLE if blocking else self._WARNING_STYLE)
        self.setText(text)
        self.adjustSize()
        self.move(int(mouse_pos.x) + 14, int(mouse_pos.y) + 14)
        self.show()
        self.raise_()

    @_check_types.do
    def hide_message(self) -> None:
        """
        Hide the overlay if it is showing.
        """

        if self.isVisible():
            self.hide()


@_check_types.do
def _awg_fits(part: _Union["_global_terminal.Terminal", "_global_splice.Splice"], wire_part: "_global_wire.Wire") -> bool:
    """
    Tell whether a wire's gauge is within a terminal's or splice's crimp range.

    A wire outside the range physically does not fit the crimp barrel, which is the
    one AWG condition that blocks a connection. AWG runs inverse to physical wire
    size, so ``awg_min`` (derived from the smallest accepted wire diameter) is the
    numerically LARGER of the two AWG numbers and ``awg_max`` the smaller. See the
    ``wire_size_dia_min`` and ``wire_size_dia_max`` setters of
    :class:`~harness_designer.database.global_db.mixins.wire_size.WireSizeMixin`,
    which always derive the AWG limits from the diameters.

    A wire with no AWG of its own (a conductor of a cable, the part of a lead) has
    nothing to compare and so fits. A limit the part does not define is not
    checked.

    :param part: The terminal's or splice's catalog part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal` |
                :class:`~harness_designer.database.global_db.splice.Splice`

    :param wire_part: The wire's catalog part.
    :type wire_part: :class:`~harness_designer.database.global_db.wire.Wire`

    :returns: ``True`` when the wire fits.
    :rtype: bool
    """

    awg_min = part.wire_size_awg_min
    awg_max = part.wire_size_awg_max
    wire_awg = wire_part.size_awg

    # a conductor of a cable (the part of a lead) can have no AWG of its own: nothing to compare, so nothing to block
    if wire_awg is None:
        return True

    if awg_min is not None and wire_awg > awg_min:
        return False

    if awg_max is not None and wire_awg < awg_max:
        return False

    return True


@_check_types.do
def capacity_warning(
    attached_wires: list["_wire.Wire"],
    part: _Union["_global_terminal.Terminal", "_global_splice.Splice"],
    wire_part: "_global_wire.Wire",
    label: str
) -> str | None:

    """
    Build the warning for a terminal or splice filled past its cross-section.

    The cross-sections of the wires already attached plus that of *wire_part* are
    compared with the part's ``wire_size_cross_max``.

    This never blocks anything, and only the upper bound is checked, never the
    lower one, because there is no way to know whether more wires are still going
    to be added to the same terminal or splice. A future design rules checker is
    the right place to flag one that ends up under filled. This is only a heads-up
    shown through :class:`SnapOverlay` at the moment of snapping.

    :param attached_wires: Wires already on the terminal or splice.
    :type attached_wires: list[:class:`~harness_designer.objects.wire.Wire`]

    :param part: The terminal's or splice's catalog part.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal` |
                :class:`~harness_designer.database.global_db.splice.Splice`

    :param wire_part: Catalog part of the wire being added.
    :type wire_part: :class:`~harness_designer.database.global_db.wire.Wire`

    :param label: Word naming the target in the message, ``'terminal'`` or
                  ``'splice'``.
    :type label: str

    :returns: The warning text, or ``None`` when there is no maximum, the new wire
              has no cross-section or the total still fits.
    :rtype: str | None
    """

    cross_max = part.wire_size_cross_max
    wire_cross = wire_part.size_mm2

    if cross_max is None or wire_cross is None:
        return None

    existing = sum(
        w.db_obj.part.size_mm2 for w in attached_wires
        if w.db_obj.part is not None and w.db_obj.part.size_mm2 is not None)

    total = existing + wire_cross
    if total <= cross_max:
        return None

    return (f'Combined cross-section {total:.1f} mm² exceeds this '
            f'{label}\'s maximum ({cross_max:.1f} mm²)')


@_check_types.do
def check_terminal_compat(terminal: "_terminal.Terminal",
                           wire_part: "_global_wire.Wire") -> tuple[bool, str | None, str | None]:
    """
    Check whether a wire may be attached to a terminal.

    Only a genuine AWG crimp range mismatch makes the wire incompatible. The
    combined cross-section check of :func:`capacity_warning` never blocks, it only
    supplies a warning message. A terminal with no catalog part accepts anything.

    :param terminal: The terminal being attached to.
    :type terminal: :class:`~harness_designer.objects.terminal.Terminal`

    :param wire_part: Catalog part of the wire.
    :type wire_part: :class:`~harness_designer.database.global_db.wire.Wire`

    :returns: ``(is_compatible, block_message, warning_message)``. The block
              message is set only when ``is_compatible`` is ``False``, in which
              case the warning message is ``None``.
    :rtype: tuple[bool, str | None, str | None]
    """

    term_part = terminal.db_obj.part
    if term_part is None:
        return True, None, None

    if not _awg_fits(term_part, wire_part):
        awg_min = term_part.wire_size_awg_min
        awg_max = term_part.wire_size_awg_max
        wire_awg = wire_part.size_awg

        if awg_min is not None and wire_awg > awg_min:
            return False, f'Wire {wire_awg} AWG — terminal min is {awg_min} AWG', None

        return False, f'Wire {wire_awg} AWG — terminal max is {awg_max} AWG', None

    return True, None, capacity_warning(terminal.wires, term_part, wire_part, 'terminal')


@_check_types.do
def check_splice_compat(splice: "_splice.Splice",
                         wire_part: "_global_wire.Wire") -> tuple[bool, str | None, str | None]:
    """
    Check whether a wire may be attached to a splice.

    Works like :func:`check_terminal_compat`. A splice with no catalog part accepts
    anything. Two extra rules apply to a solder sleeve (the shield terminator of a
    cable, see ``SHIELD_SLEEVE_DESIGN.md``):

    * A sleeve takes one wire, its pigtail, so it is refused when it already has a
      wire on its branch point.
    * For a sleeve that does not come with a pigtail, the cable it is on and the
      wire being added must fit in it together, side by side.

    Only the single-crimp splice variety is handled for the AWG range (the only one
    that can be attached interactively), using the same convention as
    ``handlers.splice_handler._wire_fits``.

    A splice has only 2 real crimp locations (confirmed 2026-08-06). There is no
    third branch crimp: the branch point is only a software and visual convenience
    for attaching and drawing a wire there. ``start_sibling`` and ``stop_sibling``
    are the same physical through wire continuing on both sides of the splice, so
    only ONE of them counts toward the combined cross-section (summing both would
    count that wire twice). Every branch wire is a separate conductor and always
    counts.

    :param splice: The splice being attached to.
    :type splice: :class:`~harness_designer.objects.splice.Splice`

    :param wire_part: Catalog part of the wire.
    :type wire_part: :class:`~harness_designer.database.global_db.wire.Wire`

    :returns: ``(is_compatible, block_message, warning_message)``. The block
              message is set only when ``is_compatible`` is ``False``, in which
              case the warning message is ``None``.
    :rtype: tuple[bool, str | None, str | None]
    """

    splice_part = splice.db_obj.part
    if splice_part is None:
        return True, None, None

    # A solder sleeve (the shield terminator of a cable, SHIELD_SLEEVE_DESIGN.md) takes ONE wire, its pigtail: it is a snap point for a
    # wire only while it has none. A sleeve that comes with its pigtail has that wire from the moment it is added (a plain wire on
    # the branch point, see Cable.add_shield_sleeve); one without has none until the user snaps one on.
    if splice_part.is_solder_sleeve and splice.branch_wires:
        return False, 'This solder sleeve already has a pigtail', None

    # A pigtail the user adds: the cable and the pigtail must BOTH fit in the sleeve (together, side by side). The length of such a
    # pigtail is not limited; only the one a catalog sleeve comes with is (see shapes.sleeve.PIGTAIL_LENGTH_MM).
    if splice_part.is_solder_sleeve and not splice_part.has_pigtail:
        cable_diameter = _sleeve_cable_diameter(splice)
        wire_od = wire_part.od_mm or 0.0

        if cable_diameter > 0.0 and not splice_part.fits_pigtail(cable_diameter, wire_od):
            return (False,
                    f'The cable ({cable_diameter:.2f} mm) and this wire ({wire_od:.2f} mm) together do not fit this solder sleeve '
                    f'({splice_part.min_dia:.2f} to {splice_part.max_dia:.2f} mm)', None)

    if not _awg_fits(splice_part, wire_part):
        awg_min = splice_part.wire_size_awg_min
        awg_max = splice_part.wire_size_awg_max
        wire_awg = wire_part.size_awg

        if awg_min is not None and wire_awg > awg_min:
            return False, f'Wire {wire_awg} AWG — splice min is {awg_min} AWG', None

        return False, f'Wire {wire_awg} AWG — splice max is {awg_max} AWG', None

    if splice.start_sibling is not None:
        through_wire = splice.start_sibling
    else:
        through_wire = splice.stop_sibling

    attached = ([through_wire] if through_wire is not None else []) + splice.branch_wires

    return True, None, capacity_warning(attached, splice_part, wire_part, 'splice')


@_check_types.do
def _sleeve_cable_diameter(splice: "_splice.Splice") -> float:
    """
    Get the outside diameter of the cable a solder sleeve is on.

    The cable is the ``pjt_cables`` row whose start or stop shield splice is this
    sleeve (see ``Cable.add_shield_sleeve``).

    :param splice: The solder sleeve.
    :type splice: :class:`~harness_designer.objects.splice.Splice`

    :returns: The diameter in millimetres, ``0.0`` when the sleeve is not on a
              cable.
    :rtype: float
    """

    cables = splice.mainframe.project.ptables.pjt_cables_table
    sleeve_id = splice.db_obj.db_id

    for column in ('start_shield_splice_id', 'stop_shield_splice_id'):
        found = cables.select('id', **{column: sleeve_id})

        if found:
            return float(cables[found[0][0]].part.trunk_size[0])

    return 0.0


@_check_types.do
def resolve_picked(picked: _Union["_objects.ObjectBase", None]) -> _Union["_objects.ObjectBase", None]:
    """
    Unwrap a snap probe pick into the object it stands in for.

    A terminal or splice probe becomes the real ``Terminal`` or ``Splice``, so the
    placement sessions can branch on it as they would on a direct pick. A wire end
    probe needs no unwrapping: its ``position3d_id`` already matches the real end
    point, so it is treated like a hit on a real wire layout marker. Anything that
    is not a probe is returned as it is.

    :param picked: The object the picker hit.
    :type picked: :class:`~harness_designer.objects.object_base.ObjectBase` | None

    :returns: The terminal or splice behind the probe, otherwise *picked*.
    :rtype: :class:`~harness_designer.objects.object_base.ObjectBase` | None
    """

    if (
        isinstance(picked, _wire_layout.WireLayout) and
        isinstance(picked.db_obj, _pseudo_wire_layout.PseudoPJTWireLayout)
    ):
        if picked.db_obj.snap_terminal is not None:
            return picked.db_obj.snap_terminal

        if picked.db_obj.snap_splice is not None:
            return picked.db_obj.snap_splice

    return picked


@_check_types.do
def get_snap_info(picked: _Union["_objects.ObjectBase", None]) -> tuple[str | None, _Union["_terminal.Terminal", "_splice.Splice", tuple["_wire.Wire", _point.Point], None]]:
    """
    Describe what a snap probe pick stands for.

    For callers such as
    :class:`~harness_designer.handlers.wire_drag_base.WireDragMixin` that need to
    know exactly what was hit, instead of having it unwrapped or left in place the
    way :func:`resolve_picked` does.

    :param picked: The object the picker hit.
    :type picked: :class:`~harness_designer.objects.object_base.ObjectBase` | None

    :returns: ``(kind, target)``:

              * ``'terminal'``: target is the real ``Terminal``.
              * ``'splice'``: target is the real ``Splice``.
              * ``'wire_end'``: target is a ``(Wire, Point)`` pair holding the
                actual end point, not a ``'start'`` or ``'stop'`` label.
              * ``None``: target is ``None``, *picked* is not a snap probe.
    :rtype: tuple
    """

    if not (
        isinstance(picked, _wire_layout.WireLayout) and
        isinstance(picked.db_obj, _pseudo_wire_layout.PseudoPJTWireLayout)
    ):
        return None, None

    db_obj = picked.db_obj

    terminal = db_obj.snap_terminal
    if terminal is not None:
        return 'terminal', terminal

    splice = db_obj.snap_splice
    if splice is not None:
        return 'splice', splice

    wire = db_obj.snap_wire
    end_point = db_obj.snap_point
    if wire is not None and end_point is not None:
        return 'wire_end', (wire, end_point)

    return None, None


@_check_types.do
def snap_point(kind: str, target: _Union["_terminal.Terminal", "_splice.Splice", tuple["_wire.Wire", _point.Point]]) -> _point.Point | None:
    """
    Get the live position a resolved snap target sits at.

    This is where a dragged wire end is moved to. It is the same live
    :class:`~harness_designer.geometry.point.Point` the target itself uses, not a
    copy, so a caller must copy it before changing it.

    A seated terminal is inside its housing, so the snap location is its cavity's
    wire side surface (the cavity's wire point, the same one its snap probe sits on
    and the one the wire gets its extra waypoint at), never the terminal's own
    buried position (user, 2026-10-30). :func:`commit_snap` and
    ``Terminal.add_wire`` still write the real connection geometry, whatever the
    preview snapped to. A loose terminal gives its own wire position (its back
    point, not its attach position, see ``SnapProbeSet``).

    :param kind: ``'terminal'``, ``'splice'`` or ``'wire_end'``, from
                 :func:`get_snap_info`.
    :type kind: str

    :param target: The matching target from :func:`get_snap_info`.
    :type target: :class:`~harness_designer.objects.terminal.Terminal` |
                  :class:`~harness_designer.objects.splice.Splice` |
                  tuple[:class:`~harness_designer.objects.wire.Wire`,
                  :class:`~harness_designer.geometry.point.Point`]

    :returns: The point, or ``None`` for any other *kind*.
    :rtype: :class:`~harness_designer.geometry.point.Point` | None
    """

    if kind == 'terminal':
        # wire_position3d (the terminal's own back point), NOT
        # attach_position3d -- see SnapProbeSet's own docstring.
        #
        # A SEATED terminal is inside its housing: the snap location is its cavity's wire-side
        # surface (the cavity's wire point, the same one its snap probe sits on and the one the
        # wire gets its extra waypoint at), never the terminal's own buried position
        # (user, 2026-10-30). commit_snap/Terminal.add_wire still write the real connection
        # geometry regardless of where the preview snapped to.
        cavity = target.db_obj.cavity
        if cavity is not None:
            return cavity.wire_position3d

        return target.db_obj.wire_position3d

    if kind == 'splice':
        return target.obj3d.wire_position

    if kind == 'wire_end':
        _wire, end_point = target
        return end_point

    return None


@_check_types.do
def commit_snap(mainframe: "_ui.MainFrame", wire_obj: "_wire.Wire", end: str,
                 kind: str, target: _Union["_terminal.Terminal", "_splice.Splice", tuple["_wire.Wire", _point.Point]]) -> None:
    """
    Make the real connection for a snap hit on the end of a wire.

    Called when a drag is released on a snapped target, and by the 3D placement
    session's second click. What happens depends on *kind*:

    * ``'wire_end'``: the two wires are collapsed into one row with a real interior
      waypoint and wire layout at the seam, using ``merge_wire_into`` of the 3D
      wire drag handler. The other wire's row survives and *wire_obj*'s is deleted.
      Sharing a point between two separate rows is not enough (confirmed
      2026-08-05: that left two database entries where the user expects one).
    * ``'terminal'``: ``Terminal.add_wire`` is used.
    * ``'splice'``: the dragged end is moved onto the splice's branch point, the
      wire is added to the splice and set as a sibling, the schematic route is
      refreshed, and a wire layout is added at the branch point if it has none. That
      layout is only a visual cap showing the wire seated in the splice, not a
      routing bend, so its point is never tagged with a wire id or index. Every
      branch wire on a splice shares the same branch point, so a second or third
      wire must not create a second layout there.

    For a terminal or splice the wire's old end point is then deleted if no wire
    uses it any more (it can be a junction shared with another wire's end, which a
    blind delete would corrupt), except for the lead of a cable conductor: the free
    end of a lead is also the end point of its conductor row, which the cable reads
    when it is built. Last, the circuit and operating temperature are reconciled
    (:func:`~harness_designer.handlers.wire_circuit.reconcile_wire_circuit`).

    :param mainframe: The application main window.
    :type mainframe: :class:`~harness_designer.ui.MainFrame`

    :param wire_obj: The wire whose end is being connected.
    :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

    :param end: Which end is being connected, ``'start'`` or ``'stop'``.
    :type end: str

    :param kind: ``'terminal'``, ``'splice'`` or ``'wire_end'``. Anything else does
                 nothing.
    :type kind: str

    :param target: The matching target from :func:`get_snap_info`.
    :type target: :class:`~harness_designer.objects.terminal.Terminal` |
                  :class:`~harness_designer.objects.splice.Splice` |
                  tuple[:class:`~harness_designer.objects.wire.Wire`,
                  :class:`~harness_designer.geometry.point.Point`]
    """

    if kind == 'wire_end':
        # merge_wire_into absorbs wire_obj into other_wire (other_wire's row
        # survives, wire_obj's row is deleted) and drops wire_obj's own seam
        # point itself -- none of the shared stale-point cleanup below
        # applies here, and running it anyway would delete a point out from
        # under the merge.
        from ..drag_handlers.editor_3d import wire as _wire_3d  # NOQA -- avoid a cycle at import time

        other_wire, other_point = target
        # merge_wire_into's own `other_end` parameter stays a string --
        # reconstruct it here, once, right at this boundary.
        other_end = 'start' if other_point is other_wire.obj3d.start_position else 'stop'
        _wire_3d.Wire.merge_wire_into(
            mainframe.project, wire_obj, other_wire, other_end, own_end=end)
        return

    obj3d = wire_obj.obj3d
    moving_point = obj3d.start_position if end == 'start' else obj3d.stop_position
    stale_id = moving_point.db_id[:-2]

    if kind == 'terminal':
        target.add_wire(wire_obj, end)

    elif kind == 'splice':
        target_point = target.obj3d.wire_position
        branch_id = target.db_obj.branch_position3d_id

        if end == 'start':
            wire_obj.obj3d.set_start_position(target_point)
            wire_obj.db_obj.start_position3d_id = branch_id
            wire_obj.db_obj.start_position2d_id = target.db_obj.position2d_id
            wire_obj.objschematic.set_start_position(target.db_obj.position2d)
        else:
            wire_obj.obj3d.set_stop_position(target_point)
            wire_obj.db_obj.stop_position3d_id = branch_id
            wire_obj.db_obj.stop_position2d_id = target.db_obj.position2d_id
            wire_obj.objschematic.set_stop_position(target.db_obj.position2d)

        target.add_wire(wire_obj)
        wire_obj.set_sibling(target, wire_obj.obj3d.start_position if end == 'start' else wire_obj.obj3d.stop_position)
        _wire_reroute.on_wire_attached(mainframe.project, wire_obj)

        # A layout at the wire's own true end -- purely a visual cap
        # showing it properly seated into the splice, not a routing bend,
        # so the point is never tagged with wire_id/idx (unlike a
        # terminal's/cavity's own back-routing waypoints). Every branch
        # wire on this splice shares the exact same branch_position3d_id
        # (never cloned -- see check_splice_compat's own docstring: a
        # splice's branch point is a software/visual convenience, not a
        # real per-wire crimp location), so a 2nd/3rd wire snapping here
        # must not create a duplicate layout at the same point.
        ptables = mainframe.project.ptables
        existing = ptables.pjt_wire_layouts_table.select('id', position3d_id=branch_id)
        if not existing:
            layout_db = ptables.pjt_wire_layouts_table.insert(branch_id)
            layout_obj = _wire_layout.WireLayout(mainframe, layout_db)
            mainframe.project.add_wire_layout(layout_obj)

    else:
        return

    # Only delete the wire's own now-superseded point if nothing else in
    # the project still references it -- it can be a plain junction shared
    # with another wire's own endpoint (see dragging.EndpointDragObject's
    # own docstring), which a blind delete would corrupt.
    project = mainframe.project
    still_referenced = any(
        w.obj3d.start_position.db_id[:-2] == stale_id or
        w.obj3d.stop_position.db_id[:-2] == stale_id
        for w in project.wires)

    # The free end of a lead is also the END POINT of its cable conductor (the conductor row keeps pointing at it, and the cable
    # reads it when it is built): the lead let go of it, the conductor did not.
    if not still_referenced and wire_obj.db_obj.is_cable_lead:
        still_referenced = True

    if not still_referenced:
        mainframe.project.ptables.pjt_points3d_table[stale_id].delete()

    _wire_circuit.reconcile_wire_circuit(project, wire_obj)
