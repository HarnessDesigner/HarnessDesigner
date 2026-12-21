# (c) 2025-2026 Kevin G. Schlosser

"""
One thread per canvas that does the canvas's drawing.

The thread has its own GL context, sharing buffers, textures and shaders with
the canvas's context, and draws into its own
framebuffers. The canvas's context stays on the main thread, whose paint only
copies the newest finished picture to the screen:

* anything that changes what the canvas shows marks the canvas dirty and wakes the thread: :meth:`RenderThread.request`
  (``CanvasBase.update`` does it). Nobody else asks Qt for a paint;
* render thread: wait for a request, draw a picture, emit ``frame_ready``, then **stall** until the picture has been swapped
  in;
* main thread: ``frame_ready`` asks Qt for one paint, and that paint's ``paintGL`` calls :meth:`RenderThread.present`, which
  copies the new picture to the screen and lets the thread go on. A paint Qt makes by itself (the window was moved or
  uncovered) finds no new picture, copies the one shown again and lets nothing go.

While the thread is stalled it is not reading the scene, which is the main thread's moment to change what the thread reads.
Another request made meanwhile only marks the canvas dirty again: the thread draws one more picture after it is let go.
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
from ... import logger as _logger
from ... import mouse_log as _mouse_log
from ... import check_types as _check_types

if TYPE_CHECKING:
    from . import canvas_base as _canvas_base


_PICTURES = 3


class RenderThread(QtCore.QThread):
    """
    Draws one canvas on its own thread, in its own GL context.

    The thread sleeps until :meth:`request` wakes it, draws the canvas into a
    multisampled framebuffer, resolves that into one of three picture
    framebuffers and emits :attr:`frame_ready`. The main thread then copies the
    newest finished picture to the screen with :meth:`present`.

    Public attributes:

    * canvas: The canvas that is drawn.
    * requested_size: Size in pixels of the newest picture asked for, ``None``
                      before the first request.
    * frame_seconds: How long the thread spent drawing the last picture.
    * frame_ready: Signal emitted after each :meth:`_draw` pass that was let in
                   and had a size to draw.
    """

    # a new picture is waiting; connected (queued) to the canvas, which lives on the main thread
    frame_ready = QtCore.Signal()

    @_check_types.do
    def __init__(self, canvas: "_canvas_base.CanvasBase", share_context: QtGui.QOpenGLContext, texture_format,
                 samples: int):
        """
        Create the thread, its offscreen surface and its shared GL context.

        This must be called on the main thread with *share_context* current: the
        context is made there and then moved to this thread, so that it really
        shares. One made on another thread while *share_context* is current says it
        shares and sees every buffer empty.

        :param canvas: The canvas this thread draws.
        :type canvas: :class:`~harness_designer.gl.canvas_base.canvas_base.CanvasBase`

        :param share_context: The canvas's context, which the new context shares
                              buffers, textures and shaders with.
        :type share_context: :class:`PySide6.QtGui.QOpenGLContext`

        :param texture_format: Internal texture format used for the framebuffers.
        :type texture_format: 

        :param samples: Number of samples of the multisampled framebuffer that is
                        drawn into.
        :type samples: int

        :raises RuntimeError: A GL context that shares with *share_context* could
                              not be made.
        """

        super().__init__()

        self.canvas = canvas
        self.requested_size: tuple[int, int] | None = None
        # how long the thread spent drawing the last picture
        self.frame_seconds = 0.0

        self._texture_format = texture_format
        self._samples = samples

        # the canvas is dirty: set by request(), cleared when a picture is started
        self._wake = threading.Event()
        self._stopping = threading.Event()
        # clear from the moment a picture is published until present() has copied it to the screen (see run)
        self._swapped = threading.Event()
        self._swapped.set()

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
        """
        Ask for a picture of the given size.

        Asking again while one is being drawn gives one more after it.

        :param size: Width and height of the picture in pixels.
        :type size: tuple[int, int]

        :returns: The request's number, for :meth:`wait_for`.
        :rtype: int
        """

        self._requests += 1
        self.requested_size = size
        # marks the canvas dirty and wakes the thread; while it is stalled this is only the mark
        self._wake.set()
        return self._requests

    @_check_types.do
    def wait_for(self, number: int, timeout: float) -> bool:
        """
        Sleep until the picture for a request is finished.

        Must not be called from the main thread. Also returns as soon as the thread
        is told to stop.

        :param number: Request number returned by :meth:`request`.
        :type number: int

        :param timeout: Longest time to wait, in seconds.
        :type timeout: float

        :returns: ``False`` if the picture was not finished within *timeout*
                  seconds, otherwise ``True``.
        :rtype: bool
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
        """
        Tell whether there is a finished picture that has not been shown.

        :returns: ``True`` if the newest finished picture is not the one shown.
        :rtype: bool
        """

        with self._swap_lock:
            return self._ready is not self._shown

    @_mouse_log.MOUSE_LOG.timed('render.present')
    @_check_types.do
    def present(self, default_fbo: int) -> bool:
        """
        Copy the newest finished picture to the canvas.

        Needs the canvas's context to be current (``paintGL``). If no picture has
        been finished yet the colour buffer is only cleared. A picture that is new
        lets the stalled render thread go on once it has been copied; the one shown
        again for a paint Qt made by itself does not.

        :param default_fbo: Framebuffer object of the canvas that the picture is
                            copied into.
        :type default_fbo: int

        :returns: ``True`` if the picture is one that has not been shown before.
        :rtype: bool
        """

        with self._swap_lock:
            picture = self._ready
            new = picture is not self._shown

        if picture is None:
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)
            return False

        _, texture, width, height = picture

        try:
            if not self._read_fbo:
                self._read_fbo = int(GL.glGenFramebuffers(1))

            GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, self._read_fbo)
            GL.glFramebufferTexture2D(GL.GL_READ_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, texture, 0)
            GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, default_fbo)
            GL.glBlitFramebuffer(0, 0, width, height, 0, 0, width, height, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, default_fbo)
        finally:
            # swapped: the marker that a swap is needed is reset, and then the stalled thread, which draws into a picture
            # that is not this one, is let go (also if the copy failed, or the thread would never be let go)
            if new:
                with self._swap_lock:
                    self._shown = picture

                self._swapped.set()

        return new

    @_check_types.do
    def stop(self) -> None:
        """
        Let the thread finish the picture it is on and wait for it to end.

        Also wakes anything waiting on the scene gate or in :meth:`wait_for`.
        """

        self._stopping.set()
        self._wake.set()
        # it may be stalled until a picture is swapped in
        self._swapped.set()
        # it may be waiting for a change to its canvas to end
        self.canvas.scene_gate.wake()

        with self._drawn:
            self._drawn.notify_all()

        self.wait()

    # ---- render thread -------------------------------------------------------------------------------------------------

    def run(self) -> None:
        """
        Thread body: draw a picture each time one is requested.

        Makes the thread's own GL context current, then waits for requests until
        :meth:`stop` is called. An exception raised while drawing a frame is logged
        and the thread keeps running. The framebuffers are released before the
        context is given up.
        """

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
                    published = False

                    try:
                        published = self._draw()
                    except Exception as err:  # NOQA
                        _logger.traceback(err, 'render thread: frame failed')

                    # before the stall: a caller waiting for the picture (wait_for) is the one that has it swapped in
                    with self._drawn:
                        self._answered = number
                        self._drawn.notify_all()

                    if published:
                        # Stall until present() has copied the picture to the screen. A canvas that is not on screen is not
                        # painted, so the thread then waits until it is shown, which is what it should do.
                        self._swapped.wait()
            finally:
                self._multisampled = None
                self._pictures = [None] * _PICTURES
                self._gl_context.doneCurrent()
        except Exception as err:  # NOQA
            _logger.traceback(err, 'render thread stopped')

    @_check_types.do
    def _framebuffer(self, width: int, height: int, samples: int, depth: bool) -> QtOpenGL.QOpenGLFramebufferObject:
        """
        Make a framebuffer object using the canvas's texture format.

        :param width: Width in pixels.
        :type width: int

        :param height: Height in pixels.
        :type height: int

        :param samples: Number of samples, ``0`` for a framebuffer that is not
                        multisampled.
        :type samples: int

        :param depth: Attach a combined depth and stencil buffer when ``True``.
        :type depth: bool

        :returns: The new framebuffer object.
        :rtype: :class:`PySide6.QtOpenGL.QOpenGLFramebufferObject`
        """

        fbo_format = QtOpenGL.QOpenGLFramebufferObjectFormat()
        fbo_format.setInternalTextureFormat(self._texture_format)
        fbo_format.setSamples(samples)

        if depth:
            fbo_format.setAttachment(QtOpenGL.QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)

        return QtOpenGL.QOpenGLFramebufferObject(QtCore.QSize(width, height), fbo_format)

    @_mouse_log.MOUSE_LOG.timed('render.frame')
    @_check_types.do
    def _draw(self) -> bool:
        """
        Draw one picture and announce it.

        Runs on the render thread, inside the canvas's scene gate so that no change to it is half
        done while the frame is drawn. The canvas's ``frame_lock`` is held while
        drawing. The frame is drawn into the multisampled framebuffer, resolved into
        a picture framebuffer that is neither waiting nor on screen, and finished on
        the GPU before it is published and :attr:`frame_ready` is emitted. Nothing is
        done if the gate does not admit the frame or no usable size has been
        requested.

        :returns: ``True`` if a picture was published, which the thread then stalls on until it is swapped in.
        :rtype: bool
        """

        # no drag step is half done while this frame is drawn
        with self.canvas.scene_gate.frame(self._stopping) as admitted:
            if not admitted:
                return False

            # held while drawing: anything else that draws this canvas (a peg board print) takes it
            with self.canvas.frame_lock:
                size = self.requested_size

                if size is None or size[0] <= 0 or size[1] <= 0:
                    return False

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
                    # cleared before the picture can be seen by present(), which sets it again
                    self._swapped.clear()
                    self._ready = (index, int(self._pictures[index].texture()), width, height)

                self.frame_seconds = time.perf_counter() - started

        self.frame_ready.emit()
        return True
