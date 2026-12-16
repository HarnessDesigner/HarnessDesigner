# © 2025-2026 Kevin G. Schlosser

"""Shared base for every per-drag stateful handler, across every editor.

A concrete drag handler is constructed fresh at the moment a drag is
armed (one instance per drag, never reused across drags), called once
per mouse-move for the drag's duration, and torn down via :meth:`delete`
the moment the drag ends (commit or abort) -- same construct/call/
destroy lifecycle already proven by
:class:`~harness_designer.gl.canvas_3d.dragging.base.DragObjectBase`.

This class only holds what's genuinely identical no matter which editor
or object type is being dragged: a reference to the canvas and the
object being dragged. Everything that actually differs by *view*
(screen<->world projection math, axis locking, whether a move-arrows
gizmo exists at all) belongs on that editor's own intermediate base --
see :mod:`~.editor_3d`, :mod:`~.editor_schematic`,
:mod:`~.editor_pegboard` -- not here.
"""

from typing import TYPE_CHECKING

from ..geometry import point as _point
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..gl.canvas_base import canvas_window_base as _canvas_window_base
    from .. import objects as _objects
    from ..gl import shaders as _shaders


class DragHandlerBase:
    """
    Base class for every per drag stateful handler.

    The module docstring explains the lifecycle. Public attributes:

    * canvas: The canvas the drag is happening on.
    * target: The object being dragged.
    """

    @_check_types.do
    def __init__(self, canvas: "_canvas_window_base.CanvasWindowBase", target: "_objects.ObjectBase"):
        """
        Keep the canvas and the dragged object.

        :param canvas: The canvas this drag is happening on.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_window_base.CanvasWindowBase`

        :param target: The object being dragged.
        :type target: :class:`~harness_designer.objects.object_base.ObjectBase`
        """

        self.canvas = canvas
        self.target = target

    @property
    @_check_types.do
    def placement_position(self) -> _point.Point | None:
        """
        The point this drag is moving, shown in the status bar.

        :returns: The point, or ``None`` when there is none to show.
        :rtype: :class:`~harness_designer.geometry.point.Point` or None
        """

        return None

    @_check_types.do
    def __call__(self, delta: _point.Point, mouse_pos: _point.Point) -> None:
        """
        Apply one mouse move event's worth of movement.

        Subclasses must override this. What ``delta`` means (a raw screen space pixel
        delta or an already resolved world position) is left to each editor's own
        intermediate base, since that is where the projection math differs by view.

        ``mouse_pos`` is the real, absolute current cursor position, always the
        caller's actual mouse position and never rebuilt from an object's own
        (possibly axis locked or snapped) tracked position. Anything that needs to
        know where the cursor is now, e.g. hit testing a snap probe, must use
        ``mouse_pos`` directly rather than derive it from ``delta`` plus a stored
        anchor: an axis locked object's screen position drifts away from the real
        cursor trail over a drag, so rebuilding from it accumulates error.

        :param delta: The movement of this event.
        :type delta: :class:`~harness_designer.geometry.point.Point`

        :param mouse_pos: Current cursor position, in screen space.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :raises NotImplementedError: Always; subclasses provide the behaviour.
        """

        raise NotImplementedError

    @_check_types.do
    def delete(self) -> None:
        """
        End the drag and release whatever the handler acquired.

        That can be a gizmo, snap probes, an overlay, a cached collision candidate
        list and so on. It is called exactly once, on a normal commit and on an abort
        alike. The default does nothing.
        """

        pass

    @_check_types.do
    def render(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw whatever visual aid the drag owns (a gizmo, an overlay, ...).

        Called through ``BaseVar.render_handler()``; see that method. The default draws
        nothing, which is right for every 2D editor drag: a locked top down projection
        has no ambiguous axis, so there is no move arrows gizmo to show.
        :class:`~harness_designer.drag_handlers.editor_3d.DragHandler3D` overrides
        this to draw its axis lock arrows.

        :param shaders: The shader programs of the frame being drawn.
        :type shaders: :class:`~harness_designer.gl.shaders.shader_program.ShaderProgram`
        """

        pass
