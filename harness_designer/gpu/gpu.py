# © 2025-2026 Kevin G. Schlosser

"""Entry point for :mod:`harness_designer.gpu` -- picks, loads, and queries
whichever vendor GPU backend actually applies to this machine.

:class:`GPU` is the one thing the rest of the app should ever import from
this package (``from harness_designer.gpu import GPU``) -- everything else
here (per-vendor subpackages, :mod:`.gl_meminfo`, :mod:`.gpu_specs_lookup`,
:mod:`.os_vram_usage`, ...) is an implementation detail ``GPU.detect()``
drives, not a separate public surface.
"""

from typing import TYPE_CHECKING, Any, Union as _Union

from .gpu_base import GPUAttribute
from .gpu_vendor import get as _get_vendor
from .gpu_vendor import GPU_NVIDIA, GPU_AMD, GPU_APPLE, GPU_INTEL
from .backend_base import GPUBackend as _GPUBackend
from .. import logger as _logger
from .. import check_types as _check_types


if TYPE_CHECKING:
    import pyopencl as _cl


class GPU:
    """
    Detected GPU details and the detection and fallback logic that fills them.

    Public attributes:

    * device: Optional OpenCL device used for fallback estimation.
    * driver_name, driver_version, driver_date: Driver details.
    * gpu_model, gpu_name, gpu_manufacturer, gpu_serial, gpu_cores: Identity of
      the card.
    * architecture, generation, foundry: Static model details.
    * vram_size, vram_width, vram_use, memory_type, memory_bandwidth: Video
      memory.
    * gpu_engine, memory_engine: Engine utilization.
    * soc_clock, boost_clock, memory_clock: Clock speeds.
    * pcie_max_width, pcie_width, pcie_max_speed, pcie_speed, pcie_bandwidth,
      pcie_version: Bus details.
    * fan_speed_rpm, fan_speed: Fan readings.
    * gpu_temp: Temperature.

    Each metric is a :class:`~harness_designer.gpu.gpu_base.GPUAttribute`.
    """

    @_check_types.do
    def __init__(self, opencl_device: _Union["_cl.Device", None] = None):
        """
        Create the attribute set, with every value ``'Unknown'``.

        :param opencl_device: Optional OpenCL device exposing ``global_mem_size``,
                              used for fallback estimation.
        :type opencl_device: :class:`pyopencl.Device` | None
        """

        self.device = opencl_device

        self.driver_name = GPUAttribute('Name: ')
        self.driver_version = GPUAttribute('Version: ')
        self.driver_date = GPUAttribute('Release Date: ')

        self.gpu_model = GPUAttribute('Model: ')
        self.gpu_name = GPUAttribute('Name: ')
        self.gpu_manufacturer = GPUAttribute('Manufacturer: ')
        self.gpu_serial = GPUAttribute('Serial Number: ')
        self.gpu_cores = GPUAttribute('Core Count: ')
        self.architecture = GPUAttribute('Architecture: ')
        self.generation = GPUAttribute('Generation: ')
        self.foundry = GPUAttribute('Foundry: ')

        self.vram_size = GPUAttribute('Total Size: ')
        self.vram_width = GPUAttribute('Bus Width: ')
        self.vram_use = GPUAttribute('Used: ')
        self.memory_type = GPUAttribute('Type: ')
        self.memory_bandwidth = GPUAttribute('Bandwidth: ')

        self.gpu_engine = GPUAttribute('GPU Engine Utilization: ')
        self.memory_engine = GPUAttribute('Memory Engine Utilization: ')

        self.soc_clock = GPUAttribute('SOC: ')
        self.boost_clock = GPUAttribute('Boost (rated): ')
        self.memory_clock = GPUAttribute('Memory: ')

        self.pcie_max_width = GPUAttribute('Max Bus Width: ')
        self.pcie_width = GPUAttribute('Used Bus Width: ')
        self.pcie_max_speed = GPUAttribute('Max Bus Speed: ')
        self.pcie_speed = GPUAttribute('Used Bus Speed: ')
        self.pcie_bandwidth = GPUAttribute('Bandwidth: ')
        self.pcie_version = GPUAttribute('Version: ')

        self.fan_speed_rpm = GPUAttribute('Speed (RPM): ')
        self.fan_speed = GPUAttribute('Speed (%): ')

        self.gpu_temp = GPUAttribute('Temperature: ')

    @_check_types.do
    def detect(self) -> None:
        """
        Detect the GPU vendor and populate this instance's attributes.

        An OpenGL context must be current on the calling thread, otherwise the vendor
        is unknown and only the default VRAM values are filled in.
        """

        vendor = _get_vendor()

        if vendor == GPU_NVIDIA:
            self._nvidia()
        elif vendor == GPU_AMD:
            self._amd()
        elif vendor == GPU_APPLE:
            self._apple()
        elif vendor == GPU_INTEL:
            self._intel()
        else:
            # GPU_UNKNOWN
            self._fallback()

    @_check_types.do
    def is_ok(self) -> bool:
        """
        Check whether the collected VRAM values look usable.

        :returns: ``True`` when VRAM size and usage are integers and the size is
                  positive.
        :rtype: bool
        """

        return (
            isinstance(self.vram_size.value, int) and
            isinstance(self.vram_use.value, int) and
            self.vram_size.value > 0)

    @_check_types.do
    def __str__(self) -> str:
        """
        Format the current GPU state as a multi-section report.

        :returns: Multiline summary of driver, GPU, VRAM, clock, PCIe, fan,
                  temperature and engine utilization data.
        :rtype: str
        """

        ret = [
            '==============  Driver  ================',
            f'\t{self.driver_name}',
            f'\t{self.driver_version}',
            f'\t{self.driver_date}',
            '========================================',
            '',
            '===============  GPU  ==================',
            f'\t{self.gpu_model}',
            f'\t{self.gpu_name}',
            f'\t{self.gpu_manufacturer}',
            f'\t{self.gpu_serial}',
            f'\t{self.gpu_cores}',
            f'\t{self.architecture}',
            f'\t{self.generation}',
            f'\t{self.foundry}',
            '========================================',
            '',
            '===============  VRAM  =================',
            f'\t{self.vram_size}',
            f'\t{self.vram_width}',
            f'\t{self.vram_use}',
            f'\t{self.memory_type}',
            f'\t{self.memory_bandwidth}',
            '========================================',
            '',
            '==============  Clock  =================',
            f'\t{self.soc_clock}',
            f'\t{self.boost_clock}',
            f'\t{self.memory_clock}',
            '========================================',
            '',
            '===============  PCIe  =================',
            f'\t{self.pcie_max_width}',
            f'\t{self.pcie_width}',
            f'\t{self.pcie_max_speed}',
            f'\t{self.pcie_speed}',
            f'\t{self.pcie_bandwidth}',
            f'\t{self.pcie_version}',
            '========================================',
            '',
            '===============  Fan  ==================',
            f'\t{self.fan_speed_rpm}',
            f'\t{self.fan_speed}',
            '========================================',
            '',
            f'{self.gpu_temp}',
            f'{self.gpu_engine}',
            f'{self.memory_engine}',
        ]
        return '\n'.join(ret)

    @_check_types.do
    def _backend_pairs(self, backend: _GPUBackend) -> list[tuple[GPUAttribute, Any]]:
        """
        Pair each attribute on this instance with the same value on a backend.

        The pairs are written out by hand rather than looked up by name: a misspelled
        field shows up as an ``AttributeError`` at the line that reads it, and nothing
        here needs ``getattr``/``setattr``. Every name must also exist on
        :class:`~harness_designer.gpu.backend_base.GPUBackend` (its
        ``ATTRIBUTE_NAMES`` lists the same thirty).

        :param backend: Backend whose values are being collected.
        :type backend: :class:`~harness_designer.gpu.backend_base.GPUBackend`

        :returns: One ``(attribute, value)`` pair per attribute.
        :rtype: list[tuple[GPUAttribute, Any]]
        """

        return [
            (self.driver_name, backend.driver_name),
            (self.driver_version, backend.driver_version),
            (self.driver_date, backend.driver_date),
            (self.gpu_model, backend.gpu_model),
            (self.gpu_name, backend.gpu_name),
            (self.gpu_manufacturer, backend.gpu_manufacturer),
            (self.gpu_serial, backend.gpu_serial),
            (self.gpu_cores, backend.gpu_cores),
            (self.architecture, backend.architecture),
            (self.generation, backend.generation),
            (self.foundry, backend.foundry),
            (self.vram_size, backend.vram_size),
            (self.vram_width, backend.vram_width),
            (self.vram_use, backend.vram_use),
            (self.memory_type, backend.memory_type),
            (self.memory_bandwidth, backend.memory_bandwidth),
            (self.gpu_engine, backend.gpu_engine),
            (self.memory_engine, backend.memory_engine),
            (self.soc_clock, backend.soc_clock),
            (self.boost_clock, backend.boost_clock),
            (self.memory_clock, backend.memory_clock),
            (self.pcie_max_width, backend.pcie_max_width),
            (self.pcie_width, backend.pcie_width),
            (self.pcie_max_speed, backend.pcie_max_speed),
            (self.pcie_speed, backend.pcie_speed),
            (self.pcie_bandwidth, backend.pcie_bandwidth),
            (self.pcie_version, backend.pcie_version),
            (self.fan_speed_rpm, backend.fan_speed_rpm),
            (self.fan_speed, backend.fan_speed),
            (self.gpu_temp, backend.gpu_temp),
        ]

    @_check_types.do
    def _collect_generic(self, backend: _GPUBackend) -> None:
        """
        Copy every non-``None`` metric off a vendor backend onto this instance.

        Every concrete backend exposes the same attribute names as
        :class:`~harness_designer.gpu.backend_base.GPUBackend` (see that module's
        docstring), so this one loop works for any vendor with no branching.

        :param backend: Vendor backend already queried at construction time.
        :type backend: :class:`~harness_designer.gpu.backend_base.GPUBackend`
        """

        for attr, value in self._backend_pairs(backend):
            if value is not None:
                attr.value = value

    @_check_types.do
    def _collect_gaps(self, backend: _GPUBackend) -> None:
        """
        Like :meth:`_collect_generic`, but only fill attributes still ``'Unknown'``.

        Used for the GL/table based fallback
        (:class:`~harness_designer.gpu.gl_meminfo.GLMemInfoBackend`) so it can
        supplement a vendor SDK that partially succeeded -- for example filling in
        ``architecture``/``boost_clock`` that nvapi or pyamd_adl never reported --
        without clobbering ``vram_use`` or anything else the SDK already measured for
        real.

        :param backend: Fallback backend already queried at construction time.
        :type backend: :class:`~harness_designer.gpu.backend_base.GPUBackend`
        """

        for attr, value in self._backend_pairs(backend):
            if attr.value != 'Unknown':
                continue

            if value is not None:
                attr.value = value

    @_check_types.do
    def _gl_meminfo_fallback(self) -> bool:
        """
        Run the GL/table based fallback as a gap fill.

        Always worth running regardless of whether a vendor SDK already succeeded;
        see :meth:`_collect_gaps` and the docstring of
        :mod:`~harness_designer.gpu.gl_meminfo` for why this supplements rather than
        replaces SDK data. A failure is logged as a warning.

        :returns: ``True`` if :meth:`is_ok` passes after this call.
        :rtype: bool
        """

        from .gl_meminfo import GLMemInfoBackend

        try:
            self._collect_gaps(GLMemInfoBackend())
        except Exception as err:  # NOQA
            _logger.warning(f'GLMemInfoBackend unavailable: {err!r}')

        return self.is_ok()

    @_check_types.do
    def _nvidia(self) -> None:
        """
        Collect NVIDIA metrics, fill the gaps and estimate VRAM if still needed.

        OpenGL reporting NVIDIA as the active vendor does not guarantee that ``nvapi``
        itself can get anywhere -- the shared library can be missing or fail to load
        (a separate concern from OpenGL's own ICD binding), or its import time init
        can raise for other reasons. Either way, the GL/table based fallback runs
        regardless, as a gap fill (see :meth:`_collect_gaps`) -- both to supply VRAM
        when nvapi has nothing (``GL_NVX_gpu_memory_info`` is cheap, involves no new
        library, and often still works even when nvapi cannot load at all), and to
        fill static fields (architecture, boost clock, PCIe generation, ...) that
        nvapi never reports even when it did work.
        """

        from .nvidia import NvidiaBackend

        try:
            backend = NvidiaBackend()
        except Exception as err:  # NOQA
            _logger.warning(f'NvidiaBackend unavailable: {err!r}')
            backend = None

        if backend is not None:
            self._collect_generic(backend)

        if not self._gl_meminfo_fallback():
            self._opencl_estimate(multiplier=0.5)

    @_check_types.do
    def _amd(self) -> None:
        """
        Collect AMD metrics, fill the gaps and estimate VRAM if still needed.

        See :meth:`_nvidia` for the reasoning. The VRAM half of the GL fallback here
        (``GL_ATI_meminfo``) can only produce a usable result when the GPU model
        parsed from ``GL_RENDERER`` is in the table of
        :mod:`~harness_designer.gpu.gpu_specs_lookup` (the extension itself has no
        total capacity query at all) -- when it misses, VRAM stays whatever pyamd_adl
        left it at, but static fields can still be filled in from the same table
        match.
        """

        from .amd import AMDBackend

        try:
            backend = AMDBackend()
        except Exception as err:  # NOQA
            _logger.warning(f'AMDBackend unavailable: {err!r}')
            backend = None

        if backend is not None:
            self._collect_generic(backend)

        if not self._gl_meminfo_fallback():
            self._opencl_estimate(multiplier=0.5)

    @_check_types.do
    def _intel(self) -> None:
        """
        Collect Intel metrics and estimate VRAM if required.

        No vendor SDK exists for Intel in this codebase yet
        (:class:`~harness_designer.gpu.intel.backend.IntelBackend` is a placeholder,
        currently a no-op). The GL/table based fallback
        (:mod:`~harness_designer.gpu.gl_meminfo`) *is* the primary source here: the
        combined spec table for static specs and total VRAM (Intel has never had a
        ``GL_NVX_gpu_memory_info``/``GL_ATI_meminfo`` equivalent either), and
        :mod:`~harness_designer.gpu.os_vram_usage` for the live "used" figure.
        """

        from .intel import IntelBackend

        try:
            backend = IntelBackend()
        except Exception as err:  # NOQA
            _logger.warning(f'IntelBackend unavailable: {err!r}')
            backend = None

        if backend is not None:
            self._collect_generic(backend)

        if not self._gl_meminfo_fallback():
            self._opencl_estimate(multiplier=0.4)

    @_check_types.do
    def _apple(self) -> None:
        """
        Collect Apple metrics and estimate VRAM if required.

        There is no GL based fallback step for Apple.
        """

        from .apple import AppleBackend

        try:
            backend = AppleBackend()
        except Exception as err:  # NOQA
            _logger.warning(f'AppleBackend unavailable: {err!r}')
            backend = None

        if backend is not None:
            self._collect_generic(backend)

        if not self.is_ok():
            self._opencl_estimate(multiplier=0.4)

    @_check_types.do
    def _opencl_estimate(self, multiplier: float) -> None:
        """
        Estimate VRAM values from the configured OpenCL device.

        Total memory is stored in bytes (``global_mem_size`` is already bytes per the
        OpenCL standard). It was previously divided by 1024**3 here, storing GiB,
        which both broke the ``isinstance(..., int)`` check of :meth:`is_ok` on any
        real float total and was inconsistent with every vendor backend and
        :meth:`_fallback`, which all store bytes. Used memory is computed as
        ``total - total * multiplier``.

        Without an OpenCL device the :meth:`_fallback` defaults are used.

        :param multiplier: Fraction of the total that is left out of the used figure.
        :type multiplier: float
        """

        if self.device:
            total = int(self.device.global_mem_size)
            self.vram_size.value = total
            self.vram_use.value = int(total - total * multiplier)
            return

        self._fallback()

    @_check_types.do
    def _fallback(self) -> None:  # NOQA
        """
        Fill in conservative default VRAM values.

        The defaults are 4 GiB total VRAM and 2 GiB used VRAM.
        """

        self.vram_size.value = 4294967296
        self.vram_use.value = 2147483648

    @_check_types.do
    def get_chunk_size(self, width: int, height: int, target_usage: float = 0.4) -> int:  # NOQA
        """
        Compute a render chunk height from the stored VRAM information.

        Estimates per chunk memory use for RGB ``float32`` pixels, clamps the chunk
        height to at least 50 rows and at most *height* (50 wins when *height* is
        smaller), and logs the resulting strategy.

        :param width: Image width in pixels.
        :type width: int

        :param height: Image height in pixels.
        :type height: int

        :param target_usage: Fraction of free VRAM to target.
        :type target_usage: float

        :returns: Chunk height in rows.
        :rtype: int
        """

        free_mem = self.vram_size.value - self.vram_use.value

        target_vram = free_mem * target_usage
        bytes_per_pixel = 3 * 4  # RGB float32
        target_pixels = target_vram / bytes_per_pixel

        chunk_size = int(target_pixels / width)

        # Ensure reasonable bounds
        chunk_size = max(50, min(chunk_size, height))

        num_chunks = (height + chunk_size - 1) // chunk_size
        vram_per_chunk = (width * chunk_size * bytes_per_pixel) / (1024 ** 3)

        _logger.info(f"RENDERER: Chunk strategy for {width}x{height}:")
        _logger.info(f"RENDERER:   Chunk size: {chunk_size} rows")
        _logger.info(f"RENDERER:   Num chunks: {num_chunks}")
        _logger.info(f"RENDERER:   VRAM/chunk: {vram_per_chunk:.2f}GB")

        return chunk_size
