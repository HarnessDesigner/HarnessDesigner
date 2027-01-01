# © 2025-2026 Kevin G. Schlosser

"""
Mouse handling for the Peg Board Editor canvas.
"""

from typing import TYPE_CHECKING, Union as _Union

from ..canvas_base import mouse_handler_base as _mouse_handler_base
from ... import app as _app
from ... import check_types as _check_types
from ...geometry import point as _point


if TYPE_CHECKING:
    from ... import objects as _objects
    from ...objects.objectsvar import base_var as _base_var


class MouseHandler(_mouse_handler_base.MouseHandlerBase):
    """
    Peg board version of the shared mouse handler.

    Selects which view of an object is picked and dragged, and runs the moves of a drag that pulls on the rope pull thread
    (:mod:`~harness_designer.drag_handlers.editor_pegboard.rope_pull_thread`).
    """

    @staticmethod
    @_check_types.do
    def _get_view_object(obj: "_objects.ObjectBase") -> "_base_var.BaseVar":
        """
        Get the view of an object that mouse interaction works on.

        :param obj: Project object.
        :type obj: :class:`~harness_designer.objects.ObjectBase`

        :returns: The object's peg board view.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`
        """

        return obj.objpegboard

    @_check_types.do
    def _hand_off_move(self, target: "_base_var.BaseVar", last_pos: _point.Point | None, mouse_pos: _point.Point,
                       had_motion: bool, clicked_object: _Union["_objects.ObjectBase", None]) -> bool:
        """
        Give a move of a drag that pulls to the rope pull thread.

        :param target: View object whose handler takes the move.
        :type target: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :param last_pos: Mouse position before this move.
        :type last_pos: :class:`~harness_designer.geometry.point.Point` or None

        :param mouse_pos: Mouse position now.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the drag has moved.
        :type had_motion: bool

        :param clicked_object: Object under the pointer, if the caller looked for one.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` or None

        :returns: ``True`` when the move was handed over; ``False`` when what is armed is not such a drag.
        :rtype: bool
        """

        from ...drag_handlers import editor_pegboard as _drag_pegboard  # NOQA -- avoid a cycle at import time
        from ...drag_handlers.editor_pegboard import rope_pull_thread as _rope_pull_thread  # NOQA

        handler = target._active_handler  # NOQA
        if not isinstance(handler, _drag_pegboard.DragHandlerPegboard) or not handler.runs_on_rope_thread:
            return False

        # the pointer is made of widget sizes, so it is the main thread's; it is drawn into the next picture a step asks for
        _app.CallAfter(self._place_drag_pointer, target, mouse_pos)
        _rope_pull_thread.THREAD.move(self.canvas, target, last_pos, mouse_pos, had_motion, clicked_object)
        return True

    @_check_types.do
    def _place_drag_pointer(self, target: "_base_var.BaseVar", mouse_pos: _point.Point) -> None:
        """
        Put the drag pointer where the mouse is.

        :param target: View object being dragged.
        :type target: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :param mouse_pos: Mouse position.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
        """

        self.canvas.set_drag_pointer(self._find_drag_pointer(target, mouse_pos))

    @_check_types.do
    def _wait_for_moves(self) -> None:
        """
        Wait for the rope pull thread to have run every move it was given.
        """

        from ...drag_handlers.editor_pegboard import rope_pull_thread as _rope_pull_thread  # NOQA -- avoid a cycle at import time

        _rope_pull_thread.THREAD.wait_idle()
