# © 2025-2026 Kevin G. Schlosser

"""
Draws one piece of the peg board at an exact millimetres-per-pixel.

The peg board canvas is a locked top-down orthographic view whose scale is
``camera.distance / 1000`` world millimetres per pixel (see
``gl/canvas_pegboard/camera.py``), so a piece of the board is rendered by
pointing that same camera at the piece's centre, setting the distance for the
wanted millimetres per pixel, and running the canvas's normal ``_on_draw`` into
an offscreen framebuffer of the piece's pixel size. Every object the canvas
draws comes along, the floating wire tables and concentric sections included,
exactly as they look on screen.

Everything the render changes on the live canvas (camera, size, selection,
floor, clear colour) is put back before it returns, with no event processing in
between, so the editor never paints in the print state.
"""

import contextlib
import math
from collections.abc import Iterator
from typing import TYPE_CHECKING

from OpenGL import GL
from PySide6 import QtGui, QtOpenGL

from ..geometry import point as _point
from ..gl import scene_gate as _scene_gate
from ..ui.pegboard_table import mdi_host as _mdi_host

if TYPE_CHECKING:
    from ..gl.canvas_pegboard import canvas as _canvas


# Multisampling for the print render (falls back to none if the driver refuses).
_SAMPLES = 4


def _no_op(*_, **__) -> None:
    """
    Stand in for a draw method that should draw nothing.

    :param _: Positional arguments of the replaced method, ignored.

    :param __: Keyword arguments of the replaced method, ignored.
    """


def content_bounds(canvas: "_canvas.Canvas") -> tuple[float, float, float, float] | None:
    """
    Return the bounding box of everything visible on the peg board.

    Hidden objects are skipped, as are floating tables whose owner is hidden and
    any object whose bounds are missing or not finite.

    :param canvas: The peg board's canvas.
    :type canvas: :class:`~harness_designer.gl.canvas_pegboard.canvas.Canvas`

    :returns: ``(x0, z0, x1, z1)`` in world mm, or ``None`` when there is
              nothing visible with an area.
    :rtype: tuple[float, float, float, float] | None
    """

    x0 = z0 = float('inf')
    x1 = z1 = float('-inf')

    for obj in list(canvas._objects):  # NOQA
        view = canvas._get_view_object(obj)  # NOQA
        if view is None or not getattr(view, 'is_visible', True):
            continue

        # A floating table whose owner is hidden is not drawn either.
        if getattr(view, '_anchor_is_visible', True) is False:
            continue

        bounds = view.get_bounds()
        if bounds is None:
            continue

        left, top, right, bottom = bounds
        if not all(v == v and abs(v) != float('inf') for v in bounds):
            continue

        x0 = min(x0, left)
        z0 = min(z0, top)
        x1 = max(x1, right)
        z1 = max(z1, bottom)

    if x0 == float('inf') or x1 <= x0 or z1 <= z0:
        return None

    return x0, z0, x1, z1


@contextlib.contextmanager
def sharp_tables(canvas: "_canvas.Canvas", dpi: int, scale: float) -> Iterator[None]:
    """
    Re-capture the floating tables and sections finer for the length of a print.

    The tables are live widgets drawn into a texture at
    ``mdi_host.PIXELS_PER_MM`` pixels per mm (about 150 dpi), which is soft once
    printed at 300 dpi or more. This has each one painted again at a
    whole-number multiple that gives the texture about one pixel per printed
    pixel; they are put back on exit, whether or not the block raised. Nothing
    is done when the multiple would be 1.

    This is a context manager.

    :param canvas: The peg board's canvas.
    :type canvas: :class:`~harness_designer.gl.canvas_pegboard.canvas.Canvas`

    :param dpi: Resolution the peg board is rendered at.
    :type dpi: int

    :param scale: Paper millimetres per world millimetre.
    :type scale: float

    :returns: A context manager that yields nothing.
    :rtype: Iterator[None]
    """

    wanted = math.ceil(dpi * scale / (25.4 * _mdi_host.PIXELS_PER_MM))

    views = []
    if wanted > 1:
        for obj in list(canvas._objects):  # NOQA
            view = canvas._get_view_object(obj)  # NOQA
            if hasattr(view, 'set_print_quality'):
                views.append(view)

    try:
        for view in views:
            view.set_print_quality(wanted)

        yield

    finally:
        for view in views:
            view.set_print_quality(1)


def _make_fbo(width: int, height: int) -> QtOpenGL.QOpenGLFramebufferObject:
    """
    Create an offscreen framebuffer with a depth buffer.

    Multisampling is tried first; if the driver refuses, a framebuffer without
    it is created instead.

    :param width: Width in pixels.
    :type width: int

    :param height: Height in pixels.
    :type height: int

    :returns: A valid framebuffer of the requested size.
    :rtype: :class:`~PySide6.QtOpenGL.QOpenGLFramebufferObject`

    :raises RuntimeError: If neither kind of framebuffer can be created.
    """

    for samples in (_SAMPLES, 0):
        fmt = QtOpenGL.QOpenGLFramebufferObjectFormat()
        fmt.setAttachment(QtOpenGL.QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
        fmt.setSamples(samples)

        fbo = QtOpenGL.QOpenGLFramebufferObject(width, height, fmt)
        if fbo.isValid():
            return fbo

    raise RuntimeError(f'Could not create a {width} x {height} offscreen framebuffer.')


def render_tile(canvas: "_canvas.Canvas", left: float, top: float, width_px: int,
                height_px: int, mm_per_pixel: float) -> QtGui.QImage:
    """
    Render one rectangular piece of the peg board at a fixed pixel size.

    The canvas's own camera, size, selection, floor and clear colour are
    borrowed for the render and put back before this returns, with no event
    processing in between, so the editor never paints in the print state. The
    canvas's frame lock is held for the whole time to keep its render thread
    out.

    :param canvas: The peg board's canvas.
    :type canvas: :class:`~harness_designer.gl.canvas_pegboard.canvas.Canvas`

    :param left: World X of the picture's left edge, mm.
    :type left: float

    :param top: World Z of the picture's top edge, mm.
    :type top: float

    :param width_px: Picture width in pixels.
    :type width_px: int

    :param height_px: Picture height in pixels.
    :type height_px: int

    :param mm_per_pixel: World millimetres each pixel covers.
    :type mm_per_pixel: float

    :returns: An opaque picture, white where nothing is drawn.
    :rtype: :class:`~PySide6.QtGui.QImage`

    :raises RuntimeError: If the offscreen framebuffer cannot be created.
    """

    camera = canvas.camera

    old_size = canvas.size
    old_x, _, old_z = camera.focal_position.as_float
    old_distance = camera.distance
    old_min_distance = camera._min_distance  # NOQA

    # The selected object is drawn in its own overlay pass, and a floating
    # table or section draws a selection ring of its own.
    selected = canvas._selected  # NOQA
    selected_view = None if selected is None else canvas._get_view_object(selected)  # NOQA
    ring_patched = selected_view is not None and hasattr(selected_view, '_render_selection_border')

    # the frame lock keeps the canvas's render thread out while the camera and size are borrowed; the scene gate is taken
    # before it, because the camera's moves take the gate and a frame waiting for the frame lock would never end
    with _scene_gate.SCENE.change(), canvas.frame_lock, canvas.context:
        fbo = _make_fbo(width_px, height_px)

        try:
            canvas._selected = None  # NOQA
            canvas._render_floor_after = _no_op  # NOQA
            if ring_patched:
                selected_view._render_selection_border = _no_op  # NOQA

            canvas.size = (width_px, height_px)

            # This camera's "distance" is its zoom, clamped to a range meant for
            # interactive use; a big enlargement needs finer than that.
            distance = mm_per_pixel * 1000.0
            camera._min_distance = min(old_min_distance, distance / 2.0)  # NOQA
            camera.CenterOn(_point.Point(left + width_px * mm_per_pixel / 2.0, 0.0,
                                         top + height_px * mm_per_pixel / 2.0))
            camera.distance = distance

            # A camera that did not move (same spot, same zoom) would not be
            # marked dirty, and so would keep the projection built for the
            # previous picture size.
            camera._is_dirty = True  # NOQA

            fbo.bind()
            GL.glViewport(0, 0, width_px, height_px)
            GL.glClearColor(1.0, 1.0, 1.0, 1.0)

            canvas._on_draw()  # NOQA

            # Blending leaves translucent parts with alpha below 1; the picture
            # is printed on white paper, so make every pixel opaque without
            # touching its colour.
            GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_TRUE)
            GL.glClearColor(0.0, 0.0, 0.0, 1.0)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)

            image = fbo.toImage()
            fbo.release()

        finally:
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, canvas.defaultFramebufferObject())
            GL.glViewport(0, 0, *old_size)
            GL.glClearColor(*canvas.config.background_color)

            canvas.__dict__.pop('_render_floor_after', None)
            if ring_patched:
                selected_view.__dict__.pop('_render_selection_border', None)
            canvas._selected = selected  # NOQA

            canvas.size = old_size
            camera.CenterOn(_point.Point(old_x, 0.0, old_z))
            camera.distance = old_distance
            camera._min_distance = old_min_distance  # NOQA
            camera._is_dirty = True  # NOQA

            del fbo

    canvas.update()
    return image.convertToFormat(QtGui.QImage.Format.Format_RGB32)
