# © 2025-2026 Kevin G. Schlosser
#
# Pure file-discovery + Cython transpile — no setuptools involved. Every
# discovered module compiles with identical flags (see builder/compiler.py),
# so there's no per-module metadata to track here beyond a name and a path.

"""
Find the modules to compile and transpile them to C with Cython.

setuptools is not involved. Every discovered module is compiled with the same
flags (see :mod:`builder.compiler`), so a name and a source path are all that
is tracked for each one.
"""

import os

_IGNORE_DIRS = frozenset(['__pycache__'])
_SKIP_STEMS = frozenset(['__init__', '__main__'])

# Hand-written Cython extensions that ship as .pyx source rather than being
# auto-discovered from plain .py files. Every one of these ALWAYS compiles
# as part of the wheel build, regardless of the `cythonize=false` dev-path
# flag (see wheel_build.py's own `_compile_modules`) -- unlike an
# auto-discovered module, a hand-written .pyx has no plain-.py form to fall
# back to shipping as-is.
#
# wire_routing/astar.pyx and rope_pull/rope_pull.pyx DO have a pure-Python
# fallback each module's own consumer imports in a try/except (routing.py's
# `_astar_py`, rope_pull's own rope_pull_py.py) -- they're listed here anyway
# so a from-scratch wheel build always ships the fast compiled path instead
# of silently depending on a gitignored .pyd already sitting in the tree
# from an earlier manual dev-time compile (which a clean checkout/CI build
# would never have). Found 2026-09-30: astar.pyx had been missing from this
# list all along, so every from-scratch wheel build has been shipping the
# pure-Python A* fallback in production without anyone noticing, since
# nothing short of reading this file would reveal it -- both the app and
# its tests still work either way, just slower.
#
# objects/objects_3d/wire_service_loop_search.pyx has NO pure-Python form
# at all: wire_service_loop.py imports it directly, so a build without it
# fails at import instead of running slowly.
#
# shapes/twisted_path.pyx is the same: objects_3d/wire.py imports it directly
# (the pure-Python round_bends / plan / ring_count in shapes/twisted_wire.py
# are its reference, and what the ribbon code still calls, not a fallback).
_HAND_WRITTEN_EXTENSIONS = (
    'ray_tracing/bvh.pyx',
    'gl/culling/culling.pyx',
    'wire_routing/astar.pyx',
    'rope_pull/rope_pull.pyx',
    'objects/objects_3d/wire_service_loop_search.pyx',
    'shapes/twisted_path.pyx',
)


def _iter_py_files(pkg_root):
    """
    Walk a package folder and yield the Python files that get compiled.

    ``__pycache__`` folders and ``__init__`` / ``__main__`` files are skipped.

    :param pkg_root: Folder to walk.
    :type pkg_root: str

    :returns: A generator of the ``.py`` file paths, in sorted order.
    :rtype: Iterator[str]
    """

    for entry in sorted(os.listdir(pkg_root)):
        if entry in _IGNORE_DIRS:
            continue

        path = os.path.join(pkg_root, entry)
        if os.path.isdir(path):
            yield from _iter_py_files(path)
            continue

        stem, ext = os.path.splitext(entry)
        if ext == '.py' and stem not in _SKIP_STEMS:
            yield path


def _dotted_name(pkg_name, pkg_root, file_path):
    """
    Turn a source file path into its dotted module name.

    :param pkg_name: Name of the top level package.
    :type pkg_name: str

    :param pkg_root: Folder of the top level package.
    :type pkg_root: str

    :param file_path: Source file inside ``pkg_root``.
    :type file_path: str

    :returns: The dotted module name.
    :rtype: str
    """

    rel = os.path.relpath(file_path, pkg_root)
    stem = os.path.splitext(rel)[0]
    parts = stem.split(os.sep)
    return '.'.join([pkg_name] + parts)


def discover_modules(pkg_name):
    """
    List every module of a package that must be compiled.

    That is every plain ``.py`` module plus the hand-written ``.pyx`` files in
    ``_HAND_WRITTEN_EXTENSIONS``. Paths are relative to the current directory,
    which should be the repo root: ``cythonize(build_dir=...)`` silently has no
    effect on absolute source paths.

    :param pkg_name: Package folder name, relative to the current directory.
    :type pkg_name: str

    :returns: ``(dotted_name, relative_source_path)`` pairs.
    :rtype: list[tuple[str, str]]
    """

    pkg_root = pkg_name

    modules = [
        (_dotted_name(pkg_name, pkg_root, path), path)
        for path in _iter_py_files(pkg_root)
    ]

    for rel_path in _HAND_WRITTEN_EXTENSIONS:
        parts = rel_path.split('/')
        path = os.path.join(pkg_root, *parts)
        name = '.'.join([pkg_name] + parts)[:-len('.pyx')]
        modules.append((name, path))

    return modules


def cythonize_to_c(modules, build_dir, nthreads=None):
    """
    Transpile every given module to a C file.

    The current directory must be the repo root (see :func:`discover_modules`).
    The C files go into ``build_dir`` and not beside the sources, and that folder
    is then walked to find what Cython produced instead of predicting the paths.

    Every module is declared ``freethreading_compatible``, because importing one
    that does not declare it turns the GIL back on for the whole process, so a
    new ``.pyx`` has to be safe without the GIL. ``force`` is used because Cython
    only compares timestamps and would reuse a C file made with older directives.

    :param modules: ``(dotted_name, relative_source_path)`` pairs.
    :type modules: list[tuple[str, str]]

    :param build_dir: Folder the C files are written to.
    :type build_dir: str

    :param nthreads: Number of parallel transpile jobs; ``None`` means one per
                     CPU.
    :type nthreads: int | None

    :returns: Dotted module name to the path of its C file.
    :rtype: dict[str, str]

    :raises RuntimeError: A module did not produce a C file.
    """

    from Cython.Build import cythonize

    # freethreading_compatible: importing a module that does not declare it
    # turns the GIL back on for the whole process on a free-threaded Python.
    # It applies to everything compiled here, so a new .pyx has to be safe to
    # run without the GIL.
    #
    # force: Cython only compares timestamps, so a .c left in build_dir by an
    # earlier build would be reused with the directives it was made with.
    cythonize(
        [path for _, path in modules],
        build_dir=build_dir,
        compiler_directives={'language_level': '3', 'freethreading_compatible': True},
        nthreads=nthreads or os.cpu_count(),
        force=True,
    )

    generated = {}
    for root, _dirs, files in os.walk(build_dir):
        for fname in files:
            if not fname.endswith('.c'):
                continue

            c_path = os.path.join(root, fname)
            rel = os.path.relpath(c_path, build_dir)
            stem = os.path.splitext(rel)[0]
            generated['.'.join(stem.split(os.sep))] = c_path

    c_paths = {}
    for dotted_name, _source_path in modules:
        if dotted_name not in generated:
            raise RuntimeError(
                f'cythonize did not produce a .c file for {dotted_name!r} '
                f'under {build_dir!r}'
            )
        c_paths[dotted_name] = generated[dotted_name]

    return c_paths
