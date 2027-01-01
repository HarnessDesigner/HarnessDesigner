# (c) 2025-2026 Kevin G. Schlosser

"""One lock for the GPU buffers the canvases share: any number of threads drawing from them, or one thread changing them.

The buffer classes take it themselves (``vbo.py``, ``arena_buffer.py``, ``wire_pool.py``, ``wire_batch.py``), so nothing that
uses a VBO has to know about it. The lock is an :class:`~harness_designer.gl.rw_lock.RWLock`; see ``rw_lock.py`` for how it
behaves.

Rules:

* The order is GL context first, then this lock, then ``VBOSingleton._instances_lock``, then ``arena_pool.LOCK``.
* The rules of ``rw_lock.py``.
"""

from OpenGL import GL
from PySide6 import QtGui

from .. import check_types as _check_types
from . import rw_lock as _rw_lock


@_check_types.do
def _finish_writes() -> None:
    """
    Wait until the GPU has what was written, so other contexts can use it.

    Does nothing without a current OpenGL context, as nothing can have been
    written then.
    """

    if QtGui.QOpenGLContext.currentContext() is not None:
        GL.glFinish()


VBO_LOCK = _rw_lock.RWLock(_finish_writes)


# decorator for a method that changes a shared buffer: the whole call holds VBO_LOCK.write()
writes = VBO_LOCK.writes
