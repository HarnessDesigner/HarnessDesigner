# (c) 2025-2026 Kevin G. Schlosser

"""One thread per canvas that does the canvas's drawing.

The thread has its own GL context, sharing buffers, textures and shaders with the canvas's context, and draws into its own
framebuffers. The canvas's context stays on the main thread, whose paint only copies the newest finished picture to the screen:

* main thread, ``paintGL``: :meth:`RenderThread.request` when something changed, then :meth:`RenderThread.present`;
* render thread: wait for a request, draw a picture, emit ``frame_ready``;
* main thread: ``frame_ready`` asks Qt to paint again, and that paint presents the new picture.

There are three pictures, so the thread always has one to draw into that is neither on screen nor waiting to be shown.

Dialog canvases do not use this; they draw on the main thread.
"""

import sys
import threading
import time
from typing import TYPE_CHECKING

from OpenGL import GL
from PySide6 import QtCore
from PySide6 import QtGui
from PySide6 import QtOpenGL

from .. import context as _context
from .. import scene_gate as _scene_gate
from ... import logger as _logger
from ... import check_types as _check_types

if TYPE_CHECKING:
    from . import canvas_base as _canvas_base


_PICTURES = 3


class RenderThread(QtCore.QThread):
    """Draws one canvas."""

    # a new picture is waiting; connected (queued) to the canvas, which lives on the main thread
    frame_ready = QtCore.Signal()

    @_check_types.do
    def __init__(self, canvas: "_canvas_base.CanvasBase", share_context: QtGui.QOpenGLContext, texture_format: object,
                 samples: int):
        """Main thread, with *share_context* current: made there and moved to this thread, the new context really shares (one
        made on another thread while *share_context* is current says it shares and sees every buffer empty).
        """
        super().__init__()

        self.canvas = canvas
        self.requested_size: tuple[int, int] | None = None
        # how long the thread spent drawing the last picture
        self.frame_seconds = 0.0

        self._texture_format = texture_format
        self._samples = samples

        self._wake = threading.Event()
        self._stopping = threading.Event()

        # pictures asked for, and the last request a finished picture answers (see wait_for)
        self._requests = 0
        self._answered = 0
        self._drawn = threading.Condition()

        # (picture index, texture, width, height): the newest finished one, and the one the main thread copies from
        self._swap_lock = threading.Lock()
        self._ready: tuple[int, int, int, int] | None = None
        self._shown: tuple[int, int, int, int] | None = None

        # render thread only
        self._multisampled: QtOpenGL.QOpenGLFramebufferObject | None = None
        self._pictures: list = [None] * _PICTURES

        # main thread only, in the canvas's context: what a picture's texture is attached to so it can be copied from
        self._read_fbo = 0

        self._surface = QtGui.QOffscreenSurface()
        self._surface.setFormat(share_context.format())
        self._surface.create()

        self._gl_context = QtGui.QOpenGLContext()
        self._gl_context.setFormat(share_context.format())
        self._gl_context.setShareContext(share_context)

        if not self._gl_context.create() or self._gl_context.shareContext() is None:
            raise RuntimeError('could not make a GL context that shares with the canvas')

        self._gl_context.moveToThread(self)

    # ---- main thread ---------------------------------------------------------------------------------------------------

    @_check_types.do
    def request(self, size: tuple[int, int]) -> int:
        """Ask for a picture of *size* pixels. Asking again while one is being drawn gives one more after it.

        :returns: The request's number, for :meth:`wait_for`.
        """
        self._requests += 1
        self.requested_size = size
        self._wake.set()
        return self._requests

    @_check_types.do
    def wait_for(self, number: int, timeout: float) -> bool:
        """Sleep until the picture for request *number* is finished. Not from the main thread.

        :returns: ``False`` if it was not within *timeout* seconds.
        """
        end = time.monotonic() + timeout

        with self._drawn:
            while self._answered < number and not self._stopping.is_set():
                left = end - time.monotonic()

                if left <= 0:
                    return False

                self._drawn.wait(left)

        return True

    @_check_types.do
    def has_new(self) -> bool:
        """``True`` if there is a finished picture that has not been shown."""
        with self._swap_lock:
            return self._ready is not self._shown

    @_check_types.do
    def present(self, default_fbo: int) -> bool:
        """Copy the newest finished picture to the canvas. Needs the canvas's context (``paintGL``).

        :returns: ``True`` if it is one that has not been shown before.
        """
        with self._swap_lock:
            new = self._ready is not self._shown
            self._shown = self._ready
            picture = self._shown

        if picture is None:
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)
            return False

        _, texture, width, height = picture

        if not self._read_fbo:
            self._read_fbo = int(GL.glGenFramebuffers(1))

        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, self._read_fbo)
        GL.glFramebufferTexture2D(GL.GL_READ_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, texture, 0)
        GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, default_fbo)
        GL.glBlitFramebuffer(0, 0, width, height, 0, 0, width, height, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)

        return new

    @_check_types.do
    def stop(self) -> None:
        """Let the thread finish the picture it is on and wait for it to end."""
        self._stopping.set()
        self._wake.set()
        # it may be waiting for a change to the scene to end
        _scene_gate.SCENE.wake()

        with self._drawn:
            self._drawn.notify_all()

        self.wait()

    # ---- render thread -------------------------------------------------------------------------------------------------

    def run(self) -> None:
        try:
            threading.current_thread().name = f'render {self.canvas._editor_name}'  # NOQA

            # ``with canvas.context:`` does nothing on this thread: it draws in its own context
            _context.CONTEXTS.use_own_context()

            if sys.version_info >= (3, 13) and sys._is_gil_enabled():  # NOQA
                _logger.warning('render thread: the GIL is on, so the canvases cannot draw at the same time and this is slower '
                                'than one thread. Start Python with -X gil=0')

            if not self._gl_context.makeCurrent(self._surface):
                _logger.error('render thread: its GL context could not be made current')
                return

            try:
                while True:
                    self._wake.wait()
                    self._wake.clear()

                    if self._stopping.is_set():
                        break

                    number = self._requests

                    try:
                        self._draw()
                    except Exception as err:  # NOQA
                        _logger.traceback(err, 'render thread: frame failed')

                    with self._drawn:
                        self._answered = number
                        self._drawn.notify_all()
            finally:
                self._multisampled = None
                self._pictures = [None] * _PICTURES
                self._gl_context.doneCurrent()
        except Exception as err:  # NOQA
            _logger.traceback(err, 'render thread stopped')

    @_check_types.do
    def _framebuffer(self, width: int, height: int, samples: int, depth: bool) -> QtOpenGL.QOpenGLFramebufferObject:
        fbo_format = QtOpenGL.QOpenGLFramebufferObjectFormat()
        fbo_format.setInternalTextureFormat(self._texture_format)
        fbo_format.setSamples(samples)

        if depth:
            fbo_format.setAttachment(QtOpenGL.QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)

        return QtOpenGL.QOpenGLFramebufferObject(QtCore.QSize(width, height), fbo_format)

    @_check_types.do
    def _draw(self) -> None:
        # no drag step is half done while this frame is drawn
        with _scene_gate.SCENE.frame(self._stopping) as admitted:
            if not admitted:
                return

            # held while drawing: anything else that draws this canvas (a peg board print) takes it
            with self.canvas.frame_lock:
                size = self.requested_size

                if size is None or size[0] <= 0 or size[1] <= 0:
                    return

                width, height = size
                wanted = QtCore.QSize(width, height)

                if self._multisampled is None or self._multisampled.size() != wanted:
                    self._multisampled = self._framebuffer(width, height, self._samples, True)

                with self._swap_lock:
                    busy = [picture[0] for picture in (self._ready, self._shown) if picture is not None]

                index = 0
                while index in busy:
                    index += 1

                if self._pictures[index] is None or self._pictures[index].size() != wanted:
                    self._pictures[index] = self._framebuffer(width, height, 0, False)

                started = time.perf_counter()

                self._multisampled.bind()
                GL.glViewport(0, 0, width, height)
                self.canvas.draw_frame()
                QtOpenGL.QOpenGLFramebufferObject.blitFramebuffer(self._pictures[index], self._multisampled)

                # on the GPU before the main thread's context reads it
                GL.glFinish()

                with self._swap_lock:
                    self._ready = (index, int(self._pictures[index].texture()), width, height)

                self.frame_seconds = time.perf_counter() - started

        self.frame_ready.emit()
