# © 2025-2026 Kevin G. Schlosser

"""Protractor-style rotation gizmo for mouse-driven angle changes.

Right-clicking a selected object shows three always-on activation rings
(one per Euler axis, :class:`~.rotation_ring.torus_ring.
TorusRing`). Clicking anywhere on one shows that axis's protractor -- an
object-space :class:`~.rotation_ring.inner_ring.InnerRing`
(spins with the object, grab-and-drag anywhere on its band free-rotates
about this axis) and a world-space :class:`~.rotation_ring.
outer_ring.OuterRing` (own spin fixed, hover a tick to highlight it,
click to snap the object's local zero to that exact angle) -- and dims
the other two axes' torus rings. The Euler value is the only thing ever
written -- the quaternion is rebuilt from it by :class:`_angle.Angle`
(see the Euler rule in CODEBASE_MAP.md).

Ring planes follow the nested Euler order used by
``Quaternion.from_euler`` (effective matrix ``Ry·Rx·Rz``, i.e. Z
innermost, X middle, Y outermost -- verified numerically), exactly like
the old single-ring-per-axis gizmo this replaces:

- y ring: fixed in world space (normal = world Y)
- x ring: normal = Ry @ X
- z ring: normal = Ry·Rx @ Z (full rotation applied to Z)

Each axis's outer (world-space) ring holds its OWN Euler slot at zero
while still nesting under the other two, so its own tick-zero never
moves even while the object (and the inner ring) spin past it -- see
:meth:`.rotation_ring.outer_ring.OuterRing._disc_rotation`.

This module is just the facade -- ``RotationRings`` -- that ties one
view-specific implementation per view together (mirrors the same
facade/view-package split every ``objects.*`` type already uses, e.g.
``objects.wire.Wire`` holding ``obj3d``/``objschematic``): the 3-axis 3D
gizmo lives in :mod:`.editor_3d.generic`, the single-Y-axis schematic
and pegboard ones (no torus -- see :class:`.rotation_ring.RotationRing`'s
own docstring) in :mod:`.editor_schematic.generic`/
:mod:`.editor_pegboard.generic`. Only the one matching whichever canvas
armed a given ``RotationRings`` instance is actually built -- see
:meth:`RotationRings.__init__`'s own comment.
"""

from typing import TYPE_CHECKING

from PySide6 import QtCore
from PySide6 import QtWidgets

from .editor_3d import generic as _editor_3d_generic
from .editor_3d import wire_roll as _editor_3d_wire_roll
from .editor_schematic import generic as _editor_schematic_generic
from .editor_pegboard import generic as _editor_pegboard_generic
from ..objects import object_base as _object_base
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..gl.canvas_3d import canvas as _canvas
    from ..gl.canvas_base import canvas_window_base as _canvas_window_base
    from .. import objects as _objects
    from ..gl import shaders as _shaders
    from ..geometry import angle as _angle
    from ..ui.object_browser import objectbrowser as _objectbrowser


class RotationRings(_object_base.ObjectBase):
    """Rotation gizmo shown around a selected object in angle mode.

    Deliberately NOT registered via ``mainframe.add_object`` -- rendered
    instead through ``BaseVar.render_handler()``, called directly by
    ``canvas_base.py`` at the same point as the selected object's own
    special rendering, not through the ordinary per-object scene
    pipeline. Registering it there mixed its own translucent-washer
    draws into the arbitrary per-object bucket order, ahead of the
    selected object's own deferred translucent-shell/depth-only passes
    -- since neither this gizmo's own draws nor those passes agreed on
    who owned the depth buffer at that point in the frame, both ended up
    with visibly wrong compositing.
    """

    # Class-level defaults (not just documentation) -- if __init__ raises
    # partway through constructing objschematic/objpegboard/obj3d (each
    # a real, fallible view-specific gizmo build) or before reaching
    # _angle_lock_snapshot, this instance still gets to __del__ -> delete()
    # eventually. Without these, delete() would hit a plain AttributeError
    # on whichever of these never got assigned -- raised from inside
    # __del__, which Python can only report as a swallowed "Exception
    # ignored in ..." with no useful traceback context, instead of a
    # clean no-op for the parts that never got built.
    objschematic = None
    objpegboard = None
    obj3d = None
    _angle_lock_snapshot: tuple | None = None

    # The 3D gizmo built when the 3D canvas arms this -- see WireRollRings
    _rings_3d_class = _editor_3d_generic.Rings3D

    @_check_types.do
    def __init__(self, canvas: "_canvas_window_base.CanvasWindowBase", selected: "_objects.ObjectBase"):
        """
        Build the rotation gizmo for the view whose canvas armed it.

        Only that view's gizmo is built (:attr:`obj3d`, :attr:`objschematic` or
        :attr:`objpegboard`); the other two stay ``None``. A wait cursor is shown
        while it is built.

        When the selected object's angle is not locked (only objects such as a note
        compute their own angle) it is locked here, and :meth:`delete` unlocks it
        again if the angle never changed.

        :param canvas: The canvas that armed the gizmo.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_window_base.CanvasWindowBase`

        :param selected: The object the rings surround.
        :type selected: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        mainframe = canvas.mainframe

        _object_base.ObjectBase.__init__(self, mainframe, None)
        self.selected = selected
        self._treeitem = None

        # Build ONLY the view-specific gizmo *canvas* actually armed --
        # resolved here, from *canvas* (whichever one of editor3d/
        # editor2d/editor_pegboard's own canvas armed this instance --
        # see the 3 call sites in objects_3d/objects_schematic/
        # objects_pegboard's own ``base_*.py``). The other two attributes
        # stay at their class-level ``None`` default (see above) -- each
        # view's own ``_handle_rotation_interaction`` only ever reaches
        # into its OWN matching attribute (``rings.obj3d``/
        # ``rings.objschematic``/``rings.objpegboard``), never a sibling
        # view's, so there is nothing else in the codebase that needs the
        # other two to exist. Building all three unconditionally used to
        # mean every rotation gizmo -- even a single-axis schematic/
        # pegboard one -- paid to construct the full 3-axis 3D gizmo
        # (attached-parts radius scan, 3 torus rings) AND the pegboard
        # one too, just to throw both away unused: confirmed as the
        # cause of a real, visible multi-second delay before the
        # schematic ring appeared (2026-09-22, Kevin).
        #
        # Building the gizmo (GL mesh/VBO/text construction) is still
        # real, synchronous work even for just the one view being built
        # now -- a busy cursor covers that stretch, for all 3 views,
        # rather than leaving the mouse looking unresponsive while it
        # runs. Restored as soon as construction finishes -- the actual
        # draw is one more (comparatively trivial) GL pass on the next
        # paint event.
        QtWidgets.QApplication.setOverrideCursor(
            QtCore.Qt.CursorShape.WaitCursor)
        try:
            if canvas is mainframe.editor2d.editor:
                self.objschematic = _editor_schematic_generic.Rings2D(self, selected, mainframe)
                self._render_target = self.objschematic
            elif canvas is mainframe.editor_pegboard.editor:
                self.objpegboard = _editor_pegboard_generic.RingsPegboard(self, selected, mainframe)
                self._render_target = self.objpegboard
            else:
                self.obj3d = self._rings_3d_class(self, selected, mainframe)
                self._render_target = self.obj3d
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

        # Some object types track a user-settable "is my angle locked,
        # or does something else keep computing it for me" flag --
        # currently only Note (see objects.note.Note's own
        # is_angle_locked/lock_angle/unlock_angle, which delegate to
        # objects_3d.note.Note's real camera-tracking logic), duck-typed
        # here rather than checked by isinstance -- this class has no
        # business knowing Note exists, and any future object type
        # gaining the same three members picks up the same behavior for
        # free.
        #
        # Opening the rings on one of these while it's still unlocked
        # locks it immediately -- the angle it's about to be dragged
        # from must be a real, persisted value, not whatever
        # placeholder/computed value it happened to be showing -- and
        # remembers what that angle was AT the moment of locking, so
        # :meth:`delete` (the one method every close path actually
        # calls, regardless of how the session ends) can undo the lock
        # again if it turns out to have ended without the angle ever
        # actually changing. An accidental open/close click must not
        # leave the object stuck non-following for no reason. An object
        # that was already locked before this session ever started is
        # never touched by any of this -- the lock/snapshot only happen
        # together, right here, so there's nothing to undo otherwise.
        self._angle_lock_snapshot: tuple | None = None
        if not selected.is_angle_locked:
            selected.lock_angle()
            self._angle_lock_snapshot = tuple(selected.db_obj.angle3d.as_euler_float)

    @_check_types.do
    def set_treeitem(self, treeitem: "_objectbrowser.TreeItem") -> None:
        """
        Store the object browser item for this gizmo.

        :param treeitem: The tree item.
        :type treeitem: :class:`~harness_designer.ui.object_browser.objectbrowser.TreeItem`
        """

        self._treeitem = treeitem

    @_check_types.do
    def get_treeitem(self) -> "_objectbrowser.TreeItem":
        """
        Return the stored object browser item.

        :returns: The tree item, ``None`` when none was set.
        :rtype: :class:`~harness_designer.ui.object_browser.objectbrowser.TreeItem` | None
        """

        return self._treeitem

    @_check_types.do
    def __del__(self) -> None:
        """
        Detach the gizmo when it is garbage collected, ignoring any error.

        The application may already be closing, in which case the canvas, GL context
        or database row the detach touches can be gone.
        """

        # we need to avoid an error that can occur when the application closes
        # and the rings have not yet been removed. Deleting the rings after
        # the application closes tried to update the canvas after it has already
        # been deleted and this causes a runtime error to occur
        try:
            self.delete()
        except Exception:  # NOQA
            # Deletion should normally be handled explicitly by whichever
            # object owns this gizmo (see BaseVar._delete()) before it ever
            # becomes unreachable. If it still ends up finalized here --
            # e.g. a reference cycle (self.selected <-> self._active_handler)
            # only broken by the cyclic GC, possibly as late as interpreter
            # shutdown -- the GL context/DB row it touches may already be
            # gone, and not always with a RuntimeError.
            pass

    @_check_types.do
    def delete(self) -> None:
        """
        Unbind from the tracked object and free the view gizmo's GL buffers.

        The gizmo is never registered with ``add_object`` (see the class docstring),
        so there is nothing in the main frame, tree or render loop to unregister.

        This is the one method every close path calls (a right-click toggle-off or a
        miss-click that dismisses the gizmo, see
        ``objects_3d.base_3d.Base3D._handle_rotation_interaction`` and its schematic
        and pegboard siblings), which is why the angle-lock revert is here: an angle
        that was locked by :meth:`__init__` and did not change is unlocked again.
        """

        if self._angle_lock_snapshot is not None:
            db_obj = self.selected.db_obj
            if tuple(db_obj.angle3d.as_euler_float) == self._angle_lock_snapshot:
                self.selected.unlock_angle()

        # Any of these can still be the class-level None default if
        # __init__ raised before reaching it (see the class-level
        # defaults' own comment) -- only detach whichever actually
        # finished building.
        if self.obj3d is not None:
            self.obj3d.detach()
        if self.objschematic is not None:
            self.objschematic.detach()
        if self.objpegboard is not None:
            self.objpegboard.detach()

    @_check_types.do
    def close(self) -> None:
        """
        Not supported for a rotation gizmo.

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @_check_types.do
    def drag_reading(self) -> tuple | None:
        """
        Return the angle being dragged, for the mouse pointer.

        See ``drag_reading`` on the view's own gizmo.

        :returns: The reading, or ``None`` when no inner-band drag is running.
        :rtype: tuple | None
        """

        return self._render_target.drag_reading()

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the gizmo.

        Called through ``BaseVar.render_handler()``, the same entry point every
        handler type has (see :meth:`drag_handlers.base.DragHandlerBase.render` and
        :meth:`add_handlers.base.AddHandlerBase.render`). It is passed on to the view
        gizmo that :meth:`__init__` built.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        self._render_target.render(shaders)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Do nothing; the gizmo itself cannot be selected.

        :param flag: Ignored.
        :type flag: bool
        """

        pass

    @property
    @_check_types.do
    def is_selected(self) -> bool:
        """
        Always ``False``; the gizmo itself cannot be selected.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @is_selected.setter
    @_check_types.do
    def is_selected(self, value: bool) -> None:
        """
        Do nothing; the gizmo itself cannot be selected.

        :param value: Ignored.
        :type value: bool
        """

        pass



class WireRollRings(RotationRings):
    """
    The gizmo for rolling a wire service loop about the wire it sits in.

    It is :class:`RotationRings` armed and driven the same way (the object's
    ``_active_handler``, the same mouse dispatch and render entry point), but it
    shows the single ring of
    :class:`~.editor_3d.wire_roll.WireRollRings3D` instead of the three-axis
    gizmo. It is started from the loop's context menu
    (``WireServiceLoop.start_wire_roll``), never by the right-click that arms the
    ordinary one.
    """

    _rings_3d_class = _editor_3d_wire_roll.WireRollRings3D
