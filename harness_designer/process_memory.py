# © 2025-2026 Kevin G. Schlosser

"""
This process's own OS-reported memory footprint -- independent of
anything Python's own allocator tracks.

:mod:`tracemalloc` only ever sees Python-managed allocations (anything
going through ``PyMem_*``/``PyObject_*`` -- including numpy, which registers
its own tracemalloc domain). It has no visibility at all into native
buffers a C extension allocates directly with ``malloc``, Qt widget/pixmap
backing stores, OpenGL client-side staging buffers, memory-mapped files, or
anything else the OS still charges to this process. When a reported total
(Task Manager, a support ticket, ``gpu_growth``'s VRAM figure) is much
bigger than what ``tracemalloc``/``growth`` show, that gap is the reason --
this module measures the OS's side of that gap so it can be quantified
instead of guessed at.

Windows: ``GetProcessMemoryInfo`` (``psapi.dll``) via ``ctypes`` -- no
dependency beyond the stdlib, same reasoning as this project's other
hand-rolled Windows API bindings (see e.g. :mod:`.gpu._dxgi_win`).

Linux: ``/proc/self/status`` -- ``VmRSS``/``VmData``, the same source
``ps``/``top`` themselves read.
"""

import sys

from . import check_types as _check_types


@_check_types.do
def get_process_memory() -> tuple[int | None, int | None]:
    """
    Return this process's memory footprint as the OS reports it.

    Implemented for Windows and Linux; other platforms report ``None``.

    ``rss_bytes`` is the physical (working set) memory currently resident.
    ``private_bytes`` is the memory committed to this process alone, not shared
    with others (through shared DLLs or mapped files, for example). It is the
    more useful figure when hunting a leak, since the resident set can include
    pages the process does not own exclusively.

    :returns: ``(rss_bytes, private_bytes)``. Either may be ``None`` if it is
              not available on this platform or the underlying call failed.
    :rtype: tuple[int | None, int | None]
    """

    if sys.platform == 'win32':
        return _windows_memory()

    if sys.platform.startswith('linux'):
        return _linux_memory()

    return None, None


@_check_types.do
def _windows_memory() -> tuple[int | None, int | None]:
    """
    Read the process memory counters from ``GetProcessMemoryInfo``.

    :returns: ``(working_set_bytes, private_usage_bytes)``, or ``(None, None)``
              if the call failed.
    :rtype: tuple[int | None, int | None]
    """

    import ctypes
    from ctypes import wintypes

    class _ProcessMemoryCountersEx(ctypes.Structure):
        """
        The Windows ``PROCESS_MEMORY_COUNTERS_EX`` structure.

        ``GetProcessMemoryInfo`` fills it in.  ``cb`` has to be set to the size of
        the structure before the call.  Only ``WorkingSetSize`` and
        ``PrivateUsage`` are read back by :func:`_windows_memory`.
        """

        _fields_ = [
            ('cb', wintypes.DWORD),
            ('PageFaultCount', wintypes.DWORD),
            ('PeakWorkingSetSize', ctypes.c_size_t),
            ('WorkingSetSize', ctypes.c_size_t),
            ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
            ('QuotaPagedPoolUsage', ctypes.c_size_t),
            ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
            ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
            ('PagefileUsage', ctypes.c_size_t),
            ('PeakPagefileUsage', ctypes.c_size_t),
            ('PrivateUsage', ctypes.c_size_t),
        ]

    try:
        kernel32 = ctypes.WinDLL('kernel32.dll', use_last_error=True)
        psapi = ctypes.WinDLL('psapi.dll', use_last_error=True)

        # GetCurrentProcess() returns the pseudo-handle -1 -- as a full
        # 64-bit value (0xFFFFFFFFFFFFFFFF), not the 32-bit -1 ctypes'
        # default (unset) restype of c_int would sign-extend it to. Left
        # undeclared, GetProcessMemoryInfo below receives a silently
        # truncated/corrupted handle and just fails (returns 0, no
        # exception) instead of reading this process's own memory info.
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.GetCurrentProcess.argtypes = []

        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_ProcessMemoryCountersEx),
            wintypes.DWORD]

        counters = _ProcessMemoryCountersEx()
        counters.cb = ctypes.sizeof(_ProcessMemoryCountersEx)
        handle = kernel32.GetCurrentProcess()

        ok = psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(counters), counters.cb)

        if not ok:
            return None, None

        return counters.WorkingSetSize, counters.PrivateUsage

    except Exception:  # NOQA -- psapi unavailable, or the call itself failed
        return None, None


@_check_types.do
def _linux_memory() -> tuple[int | None, int | None]:
    """
    Read the process memory figures from ``/proc/self/status``.

    :returns: ``(rss_bytes, data_segment_bytes)`` from ``VmRSS`` and ``VmData``,
              or ``(None, None)`` if the file could not be read.
    :rtype: tuple[int | None, int | None]
    """

    try:
        rss = private = None

        f = open('/proc/self/status', 'r', encoding='utf-8', errors='ignore')
        for line in f:
            if line.startswith('VmRSS:'):
                rss = int(line.split()[1]) * 1024
            elif line.startswith('VmData:'):
                private = int(line.split()[1]) * 1024

        f.close()

        return rss, private
    except Exception:  # NOQA
        return None, None
