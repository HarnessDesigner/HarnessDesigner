# © 2025-2026 Kevin G. Schlosser
#
# Pure file-discovery + Cython transpile — no setuptools involved. Every
# discovered module compiles with identical flags (see builder/compiler.py),
# so there's no per-module metadata to track here beyond a name and a path.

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
    rel = os.path.relpath(file_path, pkg_root)
    stem = os.path.splitext(rel)[0]
    parts = stem.split(os.sep)
    return '.'.join([pkg_name] + parts)


def discover_modules(pkg_name):
    """Return (dotted_name, relative_source_path) pairs to cythonize.

    Paths are relative to the current directory (expected to be the repo
    root) — Cython's cythonize(build_dir=...) silently has no effect on
    absolute source paths, so callers must chdir to the repo root before
    passing these to cythonize_to_c().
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
    """Transpile every (dotted_name, relative_source_path) pair to a .c file.

    Returns {dotted_name: generated_c_path}. Must be called with cwd at the
    repo root (see discover_modules docstring). Uses build_dir (instead of
    --inplace) so generated .c files land in a build staging area instead of
    next to the .py/.pyx sources in the repo tree — that staging area is then
    walked below to find what cythonize actually produced, rather than
    predicting the output path ourselves from the source path.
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
