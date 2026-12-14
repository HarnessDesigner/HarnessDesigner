# © 2025-2026 Kevin G. Schlosser

"""Abstract base for the invisible sphere probes used to make wire-end/
terminal/splice snapping reliable.

``gl.object_picker.find_object`` only ever registers a hit when the mouse
ray actually intersects an object's real mesh -- a terminal's/splice's own
tiny connection point (or a plain, marker-less dangling wire end) is
genuinely hard to hit exactly, which is why snapping felt "hit or miss"
before this.

The fix reuses ``objects.wire_layout.WireLayout`` itself as the hit-test
target instead of inventing a new pickable object type: a real
``WireLayout`` already renders as a sphere sized to its wire's own
``od_mm`` (see ``objects.objects_3d.wire_layout.WireLayout.__init__``) and
is already recognized by every hover/click branch in ``wire_handler.py``.
One is placed at every location a wire is allowed to snap to (every
terminal's own attach point, every splice's own branch point, every
open/dangling same-part wire end), each sized to the wire currently being
placed/dragged -- exactly the invisible snap sphere described by the
person who asked for this.
``database.project_db.pseudo_wire_layout.PseudoPJTWireLayout`` is the
pseudo ``PJTWireLayout`` row backing one -- see that module for why it
subclasses the real row type instead of duck-typing it.

Never call ``.delete()`` on a probe's ``WireLayout`` wrapper -- that runs
``_reconnect_wires()`` (assumes a real attached wire row). Tear probes
down via ``SnapProbeSet.close()``, which removes them straight from the
canvases instead (``PseudoPJTWireLayout.delete()`` is also a no-op, as a
second line of defense).

**This module holds ONLY the abstract ``SnapProbeSet``/``SnapProbeSetType``
-- deliberately kept out of :mod:`~harness_designer.handlers.wire_snap`,
which holds every other, genuinely view-agnostic helper (``SnapOverlay``,
the compatibility checks, snap-hit resolution/commit). Import THIS module
only from code that actually builds on the abstract class itself -- its
two concrete per-editor subclasses
(:class:`~harness_designer.drag_handlers.editor_3d.wire_snap.SnapProbeSet`/
:class:`~harness_designer.drag_handlers.editor_pegboard.wire_snap.
SnapProbeSet`) -- never from code that only needs the shared helpers;
import :mod:`~.wire_snap` for those instead (confirmed 2026-09-13: keeping
the two files separate means a caller that only wants ``check_terminal_compat``
or ``commit_snap`` never has to pull in the abstract probe-building
machinery it has no use for).
"""

from typing import TYPE_CHECKING, Union as _Union

import uuid as _uuid_module

from ..database.project_db import pseudo_wire_layout as _pseudo_wire_layout
from ..objects import wire_layout as _wire_layout
from . import wire_snap as _wire_snap
from .. import check_types as _check_types
from ..geometry import point as _point


if TYPE_CHECKING:
    from .. import objects as _objects
    from ..objects.objectsvar import base_var as _base_var
    from ..database.project_db import pjt_wire as _pjt_wire
    from ..database.project_db import pjt_transition_branch as _pjt_transition_branch
    from .. import ui as _ui
    from ..objects import terminal as _terminal
    from ..objects import wire as _wire
    from ..objects import splice as _splice
    from ..objects import project as _project
    from ..database.global_db import wire as _global_wire


class SnapProbeSetType(type):
    """
    Metaclass of :class:`SnapProbeSet`.

    It adds no behaviour of its own.
    """

    pass


class SnapProbeSet(metaclass=SnapProbeSetType):
    """
    Every invisible snap probe live for one wire placement or drag session.

    This is the abstract base. Each editor view subclasses it and supplies the
    static accessors that read that view's positions and view objects.

    Built once for the wire part being placed or dragged:

    * Free-standing terminal: one probe per terminal that is in no cavity, at the
                              terminal's own back point
                              (``PJTTerminal.wire_position3d``), the real physical
                              location a wire approaches and connects from outside
                              the terminal. NOT ``attach_position3d``, the
                              bare-conductor crimp point further inside the
                              terminal's body, which is never a sensible place to
                              aim the mouse at and is never used as a snap point.
                              ``Terminal.add_wire`` itself still always uses
                              ``attach_position3d`` as the wire's true outer
                              endpoint and ``wire_position3d`` as an interior
                              waypoint (confirmed 2026-08-06). The probe position
                              is purely a visual snap target and does not affect
                              the connection geometry ``add_wire`` writes.
    * Seated terminal: neither of its own points is used. The owning cavity's
                       wire-side connection point (``PJTCavity.wire_position3d``)
                       gets the probe instead, whatever the wire's size (user,
                       2026-11-12: a terminal takes several wires, so a wire that
                       is too small must still be attachable;
                       ``check_terminal_compat``'s AWG mismatch is shown as a
                       message when snapping, it never skips the probe). Both
                       terminal probe kinds resolve to the same real
                       :class:`~harness_designer.objects.terminal.Terminal` once
                       picked (see ``PseudoPJTWireLayout.snap_terminal``), so the
                       commit logic (``Terminal.add_wire``) needs no cavity
                       handling at all.
    * Splice: one probe at every splice's branch point.
    * Open wire end: one at every OTHER dangling wire endpoint of the same
                     ``part_id`` that is not anchored to a terminal or cavity.
                     *exclude_wire* is skipped, as are cable leads.

    :ivar mainframe: The application main frame.
    :ivar snap_terminals: Every terminal a probe was built for, free-standing or
                          seated (a seated terminal's own object, never its
                          cavity).
    :ivar snap_splices: Every splice a probe was built for.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 wire_part: "_global_wire.Wire",
                 exclude_wire: _Union["_wire.Wire", None] = None):
        """
        Build and register every probe for one placement or drag session.

        ``snap_terminals`` and ``snap_splices`` are purely data, since this class
        stays view-agnostic. A per-view add-wire handler (for example
        ``add_handlers.editor_3d.wire.Wire``) reads them to drive its own ambient
        "this is snappable" highlight.

        :param mainframe: The application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param wire_part: The catalog wire being placed or dragged. Probes are sized
                          to it.
        :type wire_part: :class:`~harness_designer.database.global_db.wire.Wire`

        :param exclude_wire: The wire currently being placed or dragged, which gets no
                             open-end probes. When it is a cable lead no open-end
                             probes are built at all.
        :type exclude_wire: :class:`~harness_designer.objects.wire.Wire` | None
        """

        self.mainframe = mainframe
        self._probes: list[_wire_layout.WireLayout] = []

        # Every real Terminal/Splice a probe above was actually built for
        # in this session -- i.e. every currently wire-compatible snap
        # target, free-floating or cavity-seated alike (a seated terminal's
        # own object, never its cavity -- see the loop below). Purely data;
        # this class stays view-agnostic. A per-view add-wire handler
        # (e.g. add_handlers.editor_3d.wire.Wire) reads these to drive its
        # own ambient "this is snappable" highlight -- see that module's
        # own docstring for why that highlight lives there instead of here.
        self.snap_terminals: list["_terminal.Terminal"] = []
        self.snap_splices: list["_splice.Splice"] = []

        project = mainframe.project

        for terminal in project.terminals:
            if terminal.db_obj.cavity is not None:
                # Seated -- see class docstring; the owning cavity gets the
                # probe instead, below.
                continue

            kwargs = self._get_wire_position(terminal.db_obj)

            probe = self._make_probe(wire_part, terminal=terminal, **kwargs)

            self._probes.append(probe)
            self.snap_terminals.append(terminal)

        # A seated terminal gets its probe whatever the wire's size (user, 2026-11-12): a terminal takes more than one wire, so an
        # undersized wire has to be attachable (and then the next one). The size mismatch is shown as a message when the wire is
        # snapped, never as a refusal.
        for cavity in project.cavities:
            pjt_terminal = cavity.db_obj.terminal
            if pjt_terminal is None:
                continue

            terminal = pjt_terminal.get_object()
            if terminal is None:
                continue

            kwargs = self._get_wire_position(cavity.db_obj)
            probe = self._make_probe(wire_part, terminal=terminal, **kwargs)

            self._probes.append(probe)
            self.snap_terminals.append(terminal)

        for splice in project.splices:
            kwargs = self._get_branch_position(splice.db_obj)

            probe = self._make_probe(wire_part, splice=splice, **kwargs)
            self._probes.append(probe)
            self.snap_splices.append(splice)

        # A lead of a cable's conductor neither is nor snaps to an open wire end: two wires that meet are merged into one row,
        # and a merged lead would lose its conductor. Its free end still snaps to terminals and splices, above.
        dragging_lead = exclude_wire is not None and exclude_wire.db_obj.is_cable_lead

        for wire in project.wires:
            if wire is exclude_wire or dragging_lead or wire.db_obj.is_cable_lead:
                continue

            if wire.db_obj.part_id != wire_part.db_id:
                continue

            start_anchored, stop_anchored = self._wire_end_anchors(project, wire)

            if not start_anchored:
                view_obj = self._get_view_object(wire)
                point = view_obj.start_position

                if self._is_open_wire_end(project, point):
                    kwargs = self._get_start_position(wire.db_obj)

                    probe = self._make_probe(
                        wire_part, wire=wire, end_position=point, **kwargs)

                    self._probes.append(probe)

            if not stop_anchored:
                view_obj = self._get_view_object(wire)
                point = view_obj.stop_position

                if self._is_open_wire_end(project, point):

                    kwargs = self._get_stop_position(wire.db_obj)

                    probe = self._make_probe(
                        wire_part, wire=wire, end_position=point, **kwargs)

                    self._probes.append(probe)

    @_check_types.do
    def _is_open_wire_end(self, project: "_project.Project", point: _point.Point) -> bool:
        """
        Test whether exactly one wire endpoint in the project is at a point.

        More than one means the point is a junction or merge seam, not a free dangling
        end, so it is not a valid snap target. This mirrors the "must be an endpoint,
        not a split mid-point" rule applied to real wire layout markers.

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param point: A wire's start or stop point in this view.
        :type point: :class:`~harness_designer.geometry.point.Point`

        :returns: ``True`` when only one wire end uses the point.
        :rtype: bool
        """

        point_id = point.db_id[:-2]
        count = 0

        for w in project.wires:
            view_obj = self._get_view_object(w)

            if view_obj.start_position.db_id[:-2] == point_id:
                count += 1

            if view_obj.stop_position.db_id[:-2] == point_id:
                count += 1

        return count == 1

    @_check_types.do
    def _make_probe(
        self,
        wire_part: "_global_wire.Wire",
        terminal: _Union["_terminal.Terminal", None] = None,
        wire: _Union["_wire.Wire", None] = None,
        end_position: _point.Point | None = None,
        splice: _Union["_splice.Splice", None] = None,
        position3d: _point.Point | None = None,
        position_pegboard: _point.Point | None = None,

    ) -> _wire_layout.WireLayout:

        """
        Construct and register one invisible snap probe.

        *position3d* and *position_pegboard* are independent: pass only the one that
        matches the view this probe set is for (``None`` for the other), the same as
        any other object type. A facade with a ``None`` position in a view just has no
        presence there (see ``CanvasBase.add_object``), so the probe never shows up as
        pickable in the view it wasn't built for.

        :param wire_part: The catalog wire being placed or dragged.
        :type wire_part: :class:`~harness_designer.database.global_db.wire.Wire`

        :param terminal: The terminal a pick of this probe resolves to.
        :type terminal: :class:`~harness_designer.objects.terminal.Terminal` | None

        :param wire: The wire whose open end this probe marks.
        :type wire: :class:`~harness_designer.objects.wire.Wire` | None

        :param end_position: The open end point of *wire*.
        :type end_position: :class:`~harness_designer.geometry.point.Point` | None

        :param splice: The splice a pick of this probe resolves to.
        :type splice: :class:`~harness_designer.objects.splice.Splice` | None

        :param position3d: Where the probe sits in the 3D view.
        :type position3d: :class:`~harness_designer.geometry.point.Point` | None

        :param position_pegboard: Where the probe sits in the peg board view.
        :type position_pegboard: :class:`~harness_designer.geometry.point.Point` | None

        :returns: The new probe object.
        :rtype: :class:`~harness_designer.objects.wire_layout.WireLayout`
        """

        db_obj = _pseudo_wire_layout.PseudoPJTWireLayout(None, _uuid_module.uuid4().bytes)
        db_obj.configure(wire_part, terminal=terminal, wire=wire, end_position=end_position,
                         splice=splice,
                         position3d=position3d,
                         position_pegboard=position_pegboard)

        return _wire_layout.WireLayout(self.mainframe, db_obj)

    @staticmethod
    @_check_types.do
    def _get_start_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        Position keyword arguments for a probe at a wire's start.

        Abstract: each per-editor subclass overrides it.

        :param db_obj: The wire's database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The keyword arguments to pass on to :meth:`_make_probe`.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _get_stop_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        Position keyword arguments for a probe at a wire's stop.

        Abstract: each per-editor subclass overrides it.

        :param db_obj: The wire's database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`

        :returns: The keyword arguments to pass on to :meth:`_make_probe`.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _get_branch_position(db_obj: "_pjt_transition_branch.PJTTransitionBranch") -> dict[str, _point.Point]:
        """
        Position keyword arguments for a probe at a branch point.

        Abstract: each per-editor subclass overrides it. :meth:`__init__` calls it
        with a splice's database row.

        :param db_obj: The database row that has the branch point.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_splice.PJTSplice`

        :returns: The keyword arguments to pass on to :meth:`_make_probe`.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _get_wire_position(db_obj: "_pjt_wire.PJTWire") -> dict[str, _point.Point]:
        """
        Position keyword arguments for a probe at a wire-side connection point.

        Abstract: each per-editor subclass overrides it. :meth:`__init__` calls it
        with a free-standing terminal's row, or with a cavity's row for a seated
        terminal.

        :param db_obj: The terminal or cavity database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal` |
                      :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

        :returns: The keyword arguments to pass on to :meth:`_make_probe`.
        :rtype: dict[str, :class:`~harness_designer.geometry.point.Point`]

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        """
        Return an object's view object for this probe set's editor.

        Abstract: each per-editor subclass overrides it.

        :param obj: The scene object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: The view object.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    @staticmethod
    @_check_types.do
    def _wire_end_anchors(project: "_project.Project", wire_obj: "_wire.Wire") -> tuple[bool, bool]:
        """
        Tell which ends of a wire are anchored to a cavity or terminal.

        See ``handlers.wire_drag_base.WireDragMixin.wire_end_anchors`` for the full
        rule. Whether an end is anchored is a project-wide topology fact, not a
        per-view rendering detail, so this is expected to always resolve through the
        3D concrete ``Wire``, whichever view's subclass this is.

        This class deliberately never imports any concrete per-view ``Wire`` itself:
        doing so from here would make the *abstract* base depend on one specific
        view's module, the same coupling the per-view accessors exist to avoid
        (confirmed 2026-09-13). Each concrete subclass overrides this to reach
        whichever ``Wire`` it needs, the same as every other accessor.

        :param project: The open project.
        :type project: :class:`~harness_designer.objects.project.Project`

        :param wire_obj: The wire to look at.
        :type wire_obj: :class:`~harness_designer.objects.wire.Wire`

        :returns: ``(start_anchored, stop_anchored)``.
        :rtype: tuple[bool, bool]

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    @_check_types.do
    def close(self) -> None:
        """
        Tear down every probe.

        The probes are removed straight from the canvases. ``.delete()`` is never
        called on them, see the module docstring for why.
        """

        for probe in self._probes:
            self.mainframe.remove_object(probe)

        self._probes = []
