# © 2025-2026 Kevin G. Schlosser

"""Shared base for every per-add-session stateful handler, across every
editor.

Mirrors :class:`~harness_designer.drag_handlers.base.DragHandlerBase`'s
own construct/call/destroy lifecycle -- a concrete add handler is
constructed by the object's own ``start_add`` classmethod (see e.g.
``objects.objects_3d.wire.Wire.start_add``) the moment placement begins,
attached to that view instance's own ``_active_handler`` (the same slot
drag/rotation handlers use -- see ``objectsvar.base_var.BaseVar.
handle_interaction``), called once per relevant mouse event for the
session's duration, and torn down via :meth:`delete` once placement
finishes (committed or cancelled).

Unlike a drag handler's narrow ``__call__(delta, mouse_pos)``, an add
session is a genuine multi-step interaction (hover preview, click to
commit a point, right-click to finish early, Escape to cancel outright)
spanning many separate mouse gestures rather than one continuous drag --
so it receives the exact same arguments its owning view object's own
``handle_interaction`` was called with, unpacked instead of repackaged,
and returns the same True/False "did I consume this" contract.
"""

from typing import TYPE_CHECKING, Union as _Union

from ..gl.canvas_base import interaction as _interaction
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..geometry import point as _point
    from ..gl.canvas_base import canvas_base as _canvas_base
    from ..gl.canvas_base import canvas_window_base as _canvas_window_base
    from .. import objects as _objects
    from ..gl import shaders as _shaders
    from ..objectsvar import base_var as _base_var


class AddHandlerBase:
    """
    Base class for every per-add-session stateful handler.

    A concrete handler is constructed by the object's own ``start_add``
    classmethod when placement begins, called once per mouse event for the length
    of the session and torn down with :meth:`delete` when it ends. See the module
    docstring for the reasoning behind this lifecycle.

    Public attributes:

    * ``canvas``: The canvas the session is happening on.
    * ``target``: The object being placed.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window_base.CanvasWindowBase", target: "_objects.ObjectBase"):
        """
        Store the canvas and the object being placed.

        :param canvas: The canvas this add session is happening on.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_window_base.CanvasWindowBase`

        :param target: The preview object being placed. It is already a real, fully
                       constructed facade (all 3 views built together, as usual) by
                       the time this runs; it is only ever changed in place, never
                       deleted and recreated mid-session.
        :type target: :class:`~harness_designer.objects.ObjectBase`
        """

        self.canvas = canvas
        self.target = target

    @property
    @_check_types.do
    def is_finished(self) -> bool:
        """
        Whether this session has completed, committed or cancelled.

        The owning view object's ``handle_interaction`` checks it after a call that
        returned ``True`` to decide whether to clear its ``_active_handler`` back to
        ``None``. Override it to track real state: the default assumes a single
        ``__call__`` always finishes the session, which is fine for a one-shot
        placement and wrong for anything session-like.

        :returns: Always ``True`` in this base class.
        :rtype: bool
        """

        return True

    @property
    @_check_types.do
    def placement_position(self) -> _Union["_point.Point", None]:
        """
        The point this session is placing, shown as the status bar coordinates.

        ``None`` while nothing of the placement is on screen, and the pointer's
        position is shown instead. A session that moves a preview overrides it.

        :returns: The point, or ``None``.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        return None

    @_check_types.do
    def __call__(
        self,
        last_pos: "_point.Point",
        current_pos: "_point.Point",
        had_motion: bool,
        interaction_type: _interaction.MouseInteraction,
        clicked_object: _Union["_objects.ObjectBase", None],
    ) -> bool:
        """
        Handle one mouse event of this session. Subclasses must override it.

        The arguments are exactly the ones the owning view object's
        ``handle_interaction`` received, see
        :meth:`~harness_designer.objectsvar.base_var.BaseVar.handle_interaction`.

        :param last_pos: Mouse position of the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse was dragged during this gesture.
        :type had_motion: bool

        :param interaction_type: Which mouse event happened.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, if any.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` if the session consumed the event, otherwise ``False``.
        :rtype: bool

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    @_check_types.do
    def delete(self) -> None:
        """
        End this add session and release what the handler acquired.

        Called exactly once, for a normal finish and for a cancel alike (snap probes
        and overlays are released here, for example). The default does nothing.
        """

        pass

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw whatever visual aid this add session owns.

        Called through ``BaseVar.render_handler()`` the same way as for a drag or
        rotation handler, see
        :meth:`~harness_designer.drag_handlers.base.DragHandlerBase.render` for the
        calling contract. The default does nothing: the preview object itself already
        renders through the normal per-object pipeline. Override it only where a
        session needs its own overlay, such as a snap highlight or a placement guide.

        :param shaders: The shader program of the current render pass.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        pass


@_check_types.do
def click_at(canvas: "_canvas_base.CanvasBase", view_obj: "_base_var.BaseVar", mouse_pos: "_point.Point") -> None:
    """
    Replay a mouse move and left click into a just started add session.

    The two events are given to ``view_obj`` exactly as the canvas would have
    delivered them, then the canvas's active handler pointer is released if the
    click finished the session. The empty-space right-click menus use it to place
    the new object where the right click was: a one-click placement (a housing)
    finishes at once, a multi-click one (a wire) is left armed at its next step.

    :param canvas: Canvas the session is on.
    :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

    :param view_obj: View object whose ``start_add`` armed the session.
    :type view_obj: :class:`~harness_designer.objectsvar.base_var.BaseVar`

    :param mouse_pos: Mouse position to click at.
    :type mouse_pos: :class:`~harness_designer.geometry.point.Point`
    """

    for interaction in (_interaction.MouseInteraction.MOVE, _interaction.MouseInteraction.LEFT_UP):
        view_obj.handle_interaction(mouse_pos, mouse_pos, False, interaction, None)

    if view_obj._active_handler is None and canvas.active_handler_obj is view_obj:  # NOQA
        canvas.active_handler_obj = None
