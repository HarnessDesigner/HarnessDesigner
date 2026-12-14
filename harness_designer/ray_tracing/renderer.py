# © 2025-2026 Kevin G. Schlosser

"""
OpenCL-backed rendering for the ray-tracing pipeline.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Union as _Union

import os
import threading
import time
import warnings

import numpy as np
import pyopencl as cl

from .. import gpu as _gpu
from .. import logger as _logger
from .. import check_types as _check_types


if TYPE_CHECKING:
    from . import scene as _scene


# Suppress OpenCL compiler warnings
warnings.filterwarnings('ignore', category=cl.CompilerWarning)

KERNEL_PATH = os.path.join(os.path.dirname(__file__), 'kernel.cl')

# Largest single launch, in pixels. Free memory is not the only reason to split a render: one launch
# over a huge image reports no progress until it ends, and a display GPU that stays busy for a couple
# of seconds gets reset by the OS (Windows TDR). So a render is always split at least this finely.
MAX_PIXELS_PER_CHUNK = 1_000_000

# Share of the GPU's free memory a render plans to use, scene buffers included; the display and
# other programs need the rest.
MEMORY_FRACTION = 0.8

# The kernel writes RGB float32 for every pixel.
BYTES_PER_PIXEL = 3 * 4

GIB = 1024 ** 3

# Longest the picture goes without being refreshed while a chunk's passes are still running.
PREVIEW_INTERVAL = 0.15

# Floats in the kernel's ``floor_params`` (see ``RenderSettings.floor_params``).
FLOOR_PARAMS = 24


class Renderer:

    """
    Compile the OpenCL kernel and ray trace a :class:`~.scene.Scene` in chunks.

    The render runs on a worker thread. The callbacks are called from that
    thread, so a GUI has to hand them over to its own thread (a Qt signal does).

    Public attributes:

    * scene: The scene being rendered.
    * on_chunk: Callback for each finished or refreshed band of rows.
    * on_finished: Callback for the end of a render without an error.
    * on_error: Callback for a failed render.
    * device: The OpenCL device in use.
    * gpu: Driver information for the GPU, or ``None`` when not available.
    * ctx: The OpenCL context.
    * queue: The OpenCL command queue.
    """

    @_check_types.do
    def __init__(self, scene: "_scene.Scene", on_chunk: Callable[[int, np.ndarray, float], None],
                 on_finished: Callable[[bool], None], on_error: Callable[[Exception], None]):
        """
        Store the callbacks, pick the OpenCL device and create the queue.

        Must be called on the GUI thread, because the GPU detection makes an OpenGL
        context current.

        :param scene: Scene to render; its :meth:`~.scene.Scene.build` is called on
                      the worker thread.
        :type scene: :class:`~harness_designer.ray_tracing.scene.Scene`

        :param on_chunk: ``on_chunk(start_y, rgb, progress)``, called with a band of
                         rows as a ``(rows, width, 3)`` uint8 array and the percent
                         complete.
        :type on_chunk: Callable[[int, numpy.ndarray, float], None]

        :param on_finished: ``on_finished(cancelled)``, called once the render ends
                            without an error.
        :type on_finished: Callable[[bool], None]

        :param on_error: ``on_error(exception)``, called if the render fails.
        :type on_error: Callable[[Exception], None]

        :raises RuntimeError: No OpenCL device is available.
        """

        self.scene = scene
        self.on_chunk = on_chunk
        self.on_finished = on_finished
        self.on_error = on_error

        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None

        self.device: "cl.Device | None" = None
        self.gpu: _Union[_gpu.GPU, None] = None

        self.ctx, self.queue = self.init_cl()

    @_check_types.do
    def init_cl(self) -> tuple["cl.Context", "cl.CommandQueue"]:  # NOQA
        """
        Create the OpenCL context and command queue.

        A GPU device is preferred and a CPU device is the fallback. Sets
        :attr:`device` and asks the display driver about its memory, setting
        :attr:`gpu`.

        :returns: The OpenCL context and command queue.
        :rtype: tuple[pyopencl.Context, pyopencl.CommandQueue]

        :raises RuntimeError: No OpenCL device is available.
        """

        device = None

        for device_type in (cl.device_type.GPU, cl.device_type.CPU):
            for platform in cl.get_platforms():
                try:
                    devices = platform.get_devices(device_type=device_type)
                except cl.Error:
                    continue

                if devices:
                    device = devices[0]
                    break

            if device is not None:
                break

        if device is None:
            raise RuntimeError('No OpenCL devices found')

        ctx = cl.Context([device])
        queue = cl.CommandQueue(ctx)

        self.device = device
        self.gpu = self._detect_gpu(device)

        return ctx, queue

    @_check_types.do
    def _detect_gpu(self, device: "cl.Device") -> _Union[_gpu.GPU, None]:
        """
        Read the GPU's memory from the display driver.

        :meth:`~harness_designer.gpu.GPU.detect` finds the vendor from
        ``glGetString``, which only answers on a thread that has an OpenGL context
        current, and without a vendor it falls back to a made-up 4 GiB / 2 GiB. So a
        throwaway context is made current here (the same way ``gl.info`` does) for
        the call. Must run on the GUI thread.

        :param device: The OpenCL device the render will use.
        :type device: pyopencl.Device

        :returns: The detected GPU, or ``None`` for a CPU device, when no context
                  could be made, when the vendor is not recognised or when
                  detection failed.
        :rtype: :class:`~harness_designer.gpu.GPU` | None
        """

        if not device.type & cl.device_type.GPU:
            return None

        from PySide6 import QtGui
        from ..gpu import gpu_vendor as _gpu_vendor

        fmt = QtGui.QSurfaceFormat.defaultFormat()

        surface = QtGui.QOffscreenSurface()
        surface.setFormat(fmt)
        surface.create()

        context = QtGui.QOpenGLContext()
        context.setFormat(fmt)

        try:
            if not (context.create() and context.makeCurrent(surface)):
                _logger.warning('RENDERER: no OpenGL context for GPU detection; using OpenCL memory figures')
                return None

            try:
                if _gpu_vendor.get() == _gpu_vendor.GPU_UNKNOWN:
                    _logger.warning('RENDERER: GPU vendor not recognised; using OpenCL memory figures')
                    return None

                gpu = _gpu.GPU(device)
                gpu.detect()
                return gpu
            finally:
                context.doneCurrent()
        except Exception as err:  # NOQA
            _logger.warning(f'RENDERER: GPU detection failed ({err}); using OpenCL memory figures')
            return None
        finally:
            surface.destroy()

    @_check_types.do
    def _free_memory(self) -> int:
        """
        Work out how many bytes of device memory a render can count on.

        Free memory is total minus used as the display driver reports them (see
        :meth:`_detect_gpu`). Without usable driver figures it is half of what OpenCL
        says the device has. It is never more than the OpenCL total.

        :returns: Free bytes.
        :rtype: int
        """

        total = int(self.device.global_mem_size)
        free = None

        gpu = self.gpu
        if gpu is not None:
            size, used = gpu.vram_size.value, gpu.vram_use.value

            if isinstance(size, (int, float)) and isinstance(used, (int, float)) and size > 0:
                free = int(size - used)
                _logger.info(f'RENDERER: driver reports {size / GIB:.2f} GiB total, {used / GIB:.2f} GiB used')

        if free is None or free <= 0:
            free = total // 2
            _logger.warning(f'RENDERER: no driver memory figures; assuming {free / GIB:.2f} GiB free')

        return min(free, total)

    @_check_types.do
    def _chunk_rows(self, width: int, height: int, scene_bytes: int) -> int:
        """
        Choose how many rows to render per launch.

        The smallest of: what fits in the free memory left after the scene's buffers,
        what one OpenCL buffer may hold (``max_mem_alloc_size``, often a quarter of
        the device), and :data:`MAX_PIXELS_PER_CHUNK`.

        :param width: Image width in pixels.
        :type width: int

        :param height: Image height in pixels.
        :type height: int

        :param scene_bytes: Device memory the scene's buffers already take.
        :type scene_bytes: int

        :returns: Rows per launch, at least 1 and at most ``height``.
        :rtype: int
        """

        free = self._free_memory()
        row_bytes = width * BYTES_PER_PIXEL

        by_memory = (int(free * MEMORY_FRACTION) - scene_bytes) // row_bytes
        by_buffer = int(self.device.max_mem_alloc_size) // row_bytes
        by_pixels = MAX_PIXELS_PER_CHUNK // width

        rows = max(1, min(height, by_memory, by_buffer, by_pixels))
        chunks = (height + rows - 1) // rows

        _logger.info(f'RENDERER: chunk strategy for {width}x{height}:')
        _logger.info(f'RENDERER:   free {free / GIB:.2f} GiB, scene {scene_bytes / GIB:.3f} GiB')
        _logger.info(f'RENDERER:   rows that fit: memory {by_memory}, one buffer {by_buffer}, '
                     f'pixel cap {by_pixels}')
        _logger.info(f'RENDERER:   {rows} rows per chunk, {chunks} chunks, '
                     f'{rows * row_bytes / GIB:.3f} GiB per chunk')

        return rows

    @_check_types.do
    def compile_kernel(self) -> "cl.Kernel":
        """
        Load and compile the OpenCL ray-tracing kernel from :data:`KERNEL_PATH`.

        :returns: The ``ray_trace_kernel`` kernel.
        :rtype: pyopencl.Kernel
        """

        with open(KERNEL_PATH, 'r', encoding='utf-8') as f:
            kernel_source = f.read()

        program = cl.Program(self.ctx, kernel_source).build()
        return cl.Kernel(program, 'ray_trace_kernel')

    @_check_types.do
    def start(self) -> None:
        """
        Start rendering on a daemon worker thread.
        """

        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    @_check_types.do
    def cancel(self) -> None:
        """
        Ask the render to stop.

        It is checked before each chunk and before each sampling pass, so the launch
        that is running finishes first.
        """

        self._cancel.set()

    @_check_types.do
    def _run(self) -> None:
        """
        Render on the worker thread, then report how it ended.

        Calls :attr:`on_error` with the exception when rendering fails, otherwise
        :attr:`on_finished` with whether the render was cancelled.
        """

        try:
            self._render()
        except Exception as err:  # NOQA
            self.on_error(err)
        else:
            self.on_finished(self._cancel.is_set())

    @_check_types.do
    def _render(self) -> None:
        """
        Build the scene, upload it and render it one band of rows at a time.

        Each band is rendered in ``settings.samples`` passes, which the kernel folds
        into a running average. :attr:`on_chunk` is called after the last pass of a
        band, and at most every :data:`PREVIEW_INTERVAL` seconds in between. All
        OpenCL buffers are released on the way out.
        """

        scene = self.scene
        data = scene.build()
        settings = scene.settings

        kernel = self.compile_kernel()

        mf = cl.mem_flags
        buffers = []
        scene_bytes = 0

        def upload(array: np.ndarray) -> "cl.Buffer":
            """
            Copy an array into a new read-only device buffer.

            The buffer is remembered for release and its size is added to the running
            total of scene bytes.

            :param array: Data to upload.
            :type array: :class:`numpy.ndarray`

            :returns: The new buffer.
            :rtype: pyopencl.Buffer
            """

            nonlocal scene_bytes

            array = np.ascontiguousarray(array)
            buf = cl.Buffer(self.ctx, mf.READ_ONLY | mf.COPY_HOST_PTR, hostbuf=array)
            buffers.append(buf)
            scene_bytes += array.nbytes
            return buf

        try:
            vertices_buf = upload(data.vertices)

            # Smooth normals, for the objects the viewport draws smooth. A scene with none uploads a token
            # buffer rather than spend memory on a second vertex-sized array.
            has_normals = data.vertex_normals is not None
            normals_buf = upload(data.vertex_normals if has_normals else np.zeros(3, dtype=np.float32))
            faces_buf = upload(data.faces)
            object_ids_buf = upload(data.object_ids)
            materials_buf = upload(data.materials)
            lights_buf = upload(data.lights)
            floor_buf = upload(np.array(
                settings.floor_params if settings.floor_enabled else (0.0,) * FLOOR_PARAMS,
                dtype=np.float32))
            bvh_bounds_buf = upload(data.bvh_bounds)
            bvh_structure_buf = upload(data.bvh_structure)
            bvh_indices_buf = upload(data.bvh_indices)

            if data.environment_map is not None:
                env_height, env_width = data.environment_map.shape[:2]
                env_buf = upload(data.environment_map)
            else:
                env_width = env_height = 1
                env_buf = upload(np.zeros((1, 1, 3), dtype=np.uint8))

            forward = scene.camera_target - scene.camera_origin
            forward /= np.linalg.norm(forward)
            right = np.cross(forward, scene.camera_up)
            right /= np.linalg.norm(right)
            up = np.cross(right, forward)

            width = scene.width
            height = scene.height
            aspect_ratio = width / height
            scale = np.tan(np.radians(scene.fov) / 2)

            chunk_size = self._chunk_rows(width, height, scene_bytes)
            num_chunks = (height + chunk_size - 1) // chunk_size

            chunk_image = np.empty((chunk_size, width, 3), dtype=np.float32)
            chunk_buf = cl.Buffer(self.ctx, mf.WRITE_ONLY, chunk_image.nbytes)
            buffers.append(chunk_buf)

            samples = max(1, int(settings.samples))
            last_preview = 0.0

            for chunk_idx in range(num_chunks):
                if self._cancel.is_set():
                    return

                start_y = chunk_idx * chunk_size
                end_y = min(start_y + chunk_size, height)
                chunk_height = end_y - start_y

                # Each pass looks through a different point of every pixel in the band and is folded into a
                # running average in the band's buffer. Passes are separate launches, so a long render
                # neither runs one huge kernel nor goes quiet.
                for pass_index in range(samples):
                    if self._cancel.is_set():
                        return

                    kernel.set_args(
                        vertices_buf,
                        faces_buf,
                        object_ids_buf,
                        materials_buf,
                        np.int32(len(data.faces)),
                        lights_buf,
                        np.int32(len(data.lights)),
                        bvh_bounds_buf,
                        bvh_structure_buf,
                        bvh_indices_buf,
                        chunk_buf,
                        np.int32(width),
                        np.int32(height),
                        *(np.float32(item) for item in scene.camera_origin),
                        *(np.float32(item) for item in scene.camera_target),
                        *(np.float32(item) for item in right),
                        *(np.float32(item) for item in up),
                        *(np.float32(item) for item in forward),
                        np.float32(scale),
                        np.float32(aspect_ratio),
                        np.int32(start_y),
                        np.int32(end_y),
                        np.float32(settings.ambient_intensity),
                        *(np.float32(item) for item in settings.background_color1),
                        *(np.float32(item) for item in settings.background_color2),
                        env_buf,
                        np.int32(env_width),
                        np.int32(env_height),
                        np.int32(settings.enable_gradient),
                        np.int32(data.environment_map is not None),
                        np.int32(settings.enable_reflections),
                        np.int32(settings.enable_shadows),
                        np.int32(settings.enable_ambient_occlusion),
                        np.int32(settings.enable_depth_of_field),
                        np.float32(settings.ambient_occlusion_samples),
                        np.float32(settings.ambient_occlusion_radius),
                        np.float32(settings.shadow_softness),
                        floor_buf,
                        np.uint32(settings.floor_stipple_pattern),
                        np.int32(settings.floor_stipple_phase),
                        np.int32(pass_index),
                        np.int32(samples),
                        normals_buf,
                        np.int32(has_normals)
                    )

                    cl.enqueue_nd_range_kernel(self.queue, kernel, (width, chunk_height), None)
                    self.queue.finish()

                    finished_band = pass_index == samples - 1
                    now = time.monotonic()

                    if finished_band or now - last_preview >= PREVIEW_INTERVAL:
                        last_preview = now

                        cl.enqueue_copy(self.queue, chunk_image, chunk_buf).wait()
                        rgb = (chunk_image[:chunk_height] * 255).astype(np.uint8)
                        progress = (chunk_idx + (pass_index + 1) / samples) / num_chunks * 100
                        self.on_chunk(start_y, rgb, progress)
        finally:
            for buf in buffers:
                buf.release()
