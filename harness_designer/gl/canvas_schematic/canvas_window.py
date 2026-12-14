# © 2025-2026 Kevin G. Schlosser

"""
Window widget that hosts the Schematic Editor's GL canvas.
"""

from typing import TYPE_CHECKING

from . import canvas as _canvas
from ... import check_types as _check_types
from ..canvas_base import canvas_window_base as _canvas_window_base

if TYPE_CHECKING:
    from ... import ui as _ui
    from ... import config as _config
    from ...objects import object_base as _objects_unused


class CanvasWindow(_canvas_window_base.CanvasWindowBase):
    """
    Wrapper widget around the schematic
    :class:`~harness_designer.gl.canvas_schematic.canvas.Canvas`.
    """

    @_check_types.do
    def __init__(self, mainframe: "_ui.MainFrame",
                 config: "_config.ConfigEditorSchematicType", size: tuple[int, int] | None = None):
        """
        Create the inner canvas and set up the wrapper around it.

        :param mainframe: Application main frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param config: Schematic editor configuration.
        :type config: :class:`~harness_designer.config.Config.editor_schematic`

        :param size: Width and height of the virtual canvas in pixels.
        :type size: tuple[int, int] | None
        """

        self._canvas = _canvas.Canvas(mainframe, config)

        super().__init__(mainframe, config, size)

    @_check_types.do
    def add_preview_object(self, obj: "_objects.ObjectBase") -> None:
        """
        Register a wire that is still being drawn.

        Forwards to
        :meth:`~harness_designer.gl.canvas_schematic.canvas.Canvas.add_preview_object`.

        :param obj: The wire being placed.
        :type obj: :class:`~harness_designer.objects.ObjectBase`
        """

        self._canvas.add_preview_object(obj)
