# © 2025-2026 Kevin G. Schlosser

"""
Activate the MSVC toolchain for the build process.
"""

import sys


def activate():
    """
    Locate the MSVC toolchain and set it up for the current process.

    Does nothing on platforms other than Windows. It must run before anything in
    this process invokes a native compiler (``cl.exe``, or CMake and Ninja for
    the assimp build): pyMSVC changes ``PATH``, ``INCLUDE`` and ``LIB`` in
    :data:`os.environ`, so only this process and its children see them. A
    ``VARIANT_BOOL`` attribute that pyMSVC expects is patched into
    :mod:`comtypes` before pyMSVC is imported.
    """

    if not sys.platform.startswith('win'):
        return

    import ctypes
    import comtypes._safearray  # NOQA

    # pyMSVC's comtypes usage expects VARIANT_BOOL as an attribute that some
    # comtypes versions don't define — patch it in before pyMSVC imports it.
    setattr(comtypes._safearray, 'VARIANT_BOOL', ctypes.c_short)  # NOQA

    import pyMSVC

    env = pyMSVC.setup_environment()
    print(env)
    print()
