# © 2025-2026 Kevin G. Schlosser
#
# Runtime hook for the dependency installer frozen app.
#
# pip/_vendor/distlib/scripts.py runs finder('pip._vendor.distlib').iterator('')
# at MODULE LEVEL (line ~66) to load script templates.  distlib.resources.finder()
# resolves the resource finder by matching the module's loader TYPE against a
# registry.  PyInstaller's FrozenImporter is not in that registry, so finder()
# raises DistlibException before pip can do anything useful.
#
# This hook runs before installer.py is executed.  It replaces finder() with a
# version that falls back to a plain file-system walk when the loader type is
# unrecognised, which is always the case inside a frozen app.

"""
PyInstaller runtime hook that lets pip's distlib work in a frozen app.

``pip/_vendor/distlib/scripts.py`` calls
``finder('pip._vendor.distlib')`` at module level to load its script
templates. :func:`distlib.resources.finder` picks a resource finder by the
type of the module's loader, and PyInstaller's ``FrozenImporter`` is not
registered, so it raises ``DistlibException`` before pip can do anything.

When frozen, this hook replaces ``finder()`` with a version that falls back
to reading the file system. Any error while doing so is ignored.
"""

import os
import sys

if getattr(sys, 'frozen', False):
    try:
        # Import resources.py here — it does NOT call finder() at module level,
        # so this import is safe.  Importing it also guarantees that
        # pip._vendor.distlib is in sys.modules, giving us __file__.
        import pip._vendor.distlib as _distlib_pkg  # NOQA
        import pip._vendor.distlib.resources as _res  # NOQA

        _distlib_base = os.path.dirname(_distlib_pkg.__file__)
        _orig_finder = _res.finder

        class _Resource:
            """
            Minimal stand-in for a distlib resource: a name and its bytes.
            """

            __slots__ = ('name', '_path')

            def __init__(self, name, path):
                """
                Remember the name and the file the bytes come from.

                :param name: Name of the resource.
                :type name: str

                :param path: File system path of the resource.
                :type path: str
                """

                self.name = name
                self._path = path

            @property
            def bytes(self):
                """
                Content of the file, read on each access.

                :returns: The bytes, empty if the file cannot be read.
                :rtype: bytes
                """

                try:
                    with open(self._path, 'rb') as f:
                        return f.read()
                except OSError:
                    return b''

        class _FileSystemFinder:
            """
            Resource finder that reads from a folder on disk.
            """

            def __init__(self, base):
                """
                Set the folder resources are looked up in.

                :param base: Folder of the package.
                :type base: str
                """

                self._base = base

            def iterator(self, rel=''):
                """
                Yield a resource for every entry of a folder, in name order.

                Nothing is yielded if the folder cannot be listed.

                :param rel: Folder relative to the base; empty for the base itself.
                :type rel: str

                :returns: A generator of resources.
                :rtype: Iterator[_Resource]
                """

                target = os.path.join(self._base, rel) if rel else self._base
                try:
                    for name in sorted(os.listdir(target)):
                        yield _Resource(name, os.path.join(target, name))
                except OSError:
                    return

            def find(self, rel):
                """
                Return the resource at a relative path.

                :param rel: Path relative to the base.
                :type rel: str

                :returns: The resource, or ``None`` if nothing exists there.
                :rtype: _Resource | None
                """

                path = os.path.join(self._base, rel)

                if os.path.exists(path):
                    return _Resource(os.path.basename(path), path)

        def _patched_finder(package):
            """
            Return distlib's finder for a package, or a file system one if it fails.

            :param package: Dotted package name.
            :type package: str

            :returns: The original finder's result, otherwise a
                      :class:`_FileSystemFinder`.
            :rtype: object
            """

            try:
                return _orig_finder(package)
            except Exception:  # NOQA
                if package == 'pip._vendor.distlib':
                    return _FileSystemFinder(_distlib_base)
                # Generic fallback for any other unrecognised package
                try:
                    mod = sys.modules.get(package)
                    if mod is None:
                        import importlib
                        mod = importlib.import_module(package)
                    paths = getattr(mod, '__path__', None)
                    base = paths[0] if paths else os.path.dirname(mod.__file__)
                except Exception:  # NOQA
                    base = ''
                return _FileSystemFinder(base)

        _res.finder = _patched_finder

    except Exception:  # NOQA
        pass
