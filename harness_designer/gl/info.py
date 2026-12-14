# © 2025-2026 Kevin G. Schlosser

"""
gl/info.py — query OpenGL capabilities.

wx: created a 1×1 glcanvas.GLCanvas as a temporary GL context host,
    called canvas.SetCurrent(context), then queried GL strings.

Qt:  QOffscreenSurface + QOpenGLContext achieves the same thing without
     needing a visible widget.  This matches the note in the Phase 1
     CONVERSION_LOG: "Temporary hidden wx.Frame for GL context creation →
     removed; _gl_info.get() called directly (GL info module will be
     updated in Phase 4 to use an offscreen surface)".

The public API is identical: call get(parent) once to collect and cache,
then call get() (no argument) to retrieve cached info.
"""

from typing import Union as _Union
from typing import TYPE_CHECKING

import numpy as np
from OpenGL import GL
from PySide6 import QtGui

from .. import check_types as _check_types


if TYPE_CHECKING:
    from PySide6 import QtWidgets


@_check_types.do
def _safe_gl_get_string(param: int) -> str:
    """
    Query a GL string without letting a failure propagate.

    :param param: GL enum of the string.
    :type param: int

    :returns: The string, ``'N/A'`` when GL returns nothing, or ``'Error: ...'``
              when the query raised.
    :rtype: str
    """

    try:
        result = GL.glGetString(param)
        if result is None:
            return "N/A"
        return result.decode('utf-8') if isinstance(result, bytes) else str(result)
    except Exception as e:  # noqa: BLE001
        return f"Error: {e}"


@_check_types.do
def _safe_gl_get_integer(param: int) -> int | None:
    """
    Query a GL integer without letting a failure propagate.

    :param param: GL enum of the value.
    :type param: int

    :returns: The value, or ``None`` when the query raised.
    :rtype: int | None
    """

    try:
        return GL.glGetInteger(param)
    except Exception:  # NOQA
        return None


@_check_types.do
def _safe_gl_get_integerv(param: int) -> np.ndarray | None:
    """
    Query GL integer values without letting a failure propagate.

    :param param: GL enum of the values.
    :type param: int

    :returns: The values, or ``None`` when the query raised.
    :rtype: :class:`numpy.ndarray` | None
    """

    try:
        return GL.glGetIntegerv(param)
    except Exception:  # NOQA
        return None


_info = None


@_check_types.do
def get(parent: _Union["QtWidgets.QWidget", None] = None) -> dict[str, dict[str, np.intc] | np.intc | str] | None:
    """
    Collect the OpenGL information on the first call, return it afterwards.

    While nothing is cached, a ``QOffscreenSurface`` and ``QOpenGLContext`` are made
    with the default surface format, the capabilities are queried and cached, and
    ``None`` is returned. Once cached, every call returns the dict.

    :param parent: Not used.
    :type parent: :class:`PySide6.QtWidgets.QWidget` | None

    :returns: The cached information, or ``None`` on the call that collects it.
    :rtype: dict[str, dict[str, :class:`numpy.intc`] | :class:`numpy.intc` | str] | None
    """

    global _info

    if _info is not None:
        return _info

    # --- collect via offscreen surface (replaces temporary GLCanvas) ---

    # Use the default format that was set in app.py
    # This ensures the info context is compatible with widget contexts
    fmt = QtGui.QSurfaceFormat.defaultFormat()

    surface = QtGui.QOffscreenSurface()
    surface.setFormat(fmt)
    surface.create()

    context = QtGui.QOpenGLContext()
    context.setFormat(fmt)
    context.create()
    context.makeCurrent(surface)

    try:
        _info = {
            'GFX Vendor':    _safe_gl_get_string(GL.GL_VENDOR),
            'GFX Adapter':   _safe_gl_get_string(GL.GL_RENDERER),
            'OpenGL Version': _safe_gl_get_string(GL.GL_VERSION),
            'GLSL Version':  _safe_gl_get_string(GL.GL_SHADING_LANGUAGE_VERSION),
            'Extension Count': _safe_gl_get_integer(GL.GL_NUM_EXTENSIONS),
            'Max Samples': _safe_gl_get_integer(GL.GL_MAX_SAMPLES),
            'Element Limits': {
                'Max Elements Indices':  _safe_gl_get_integer(GL.GL_MAX_ELEMENTS_INDICES),
                'Max Elements Vertices': _safe_gl_get_integer(GL.GL_MAX_ELEMENTS_VERTICES),
            },
            'Texture Capabilities': {
                'Max Texture Size':          _safe_gl_get_integer(GL.GL_MAX_TEXTURE_SIZE),
                'Max 3D Texture Size':       _safe_gl_get_integer(GL.GL_MAX_3D_TEXTURE_SIZE),
                'Max Cube Map Texture Size': _safe_gl_get_integer(GL.GL_MAX_CUBE_MAP_TEXTURE_SIZE),
                'Max Array Texture Layers':  _safe_gl_get_integer(GL.GL_MAX_ARRAY_TEXTURE_LAYERS),
                'Max Texture Image Units':   _safe_gl_get_integer(GL.GL_MAX_TEXTURE_IMAGE_UNITS),
            },
        }
    finally:
        context.doneCurrent()
        surface.destroy()

    return None
