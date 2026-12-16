# © 2025-2026 Kevin G. Schlosser
#
# Resolves PyInstaller --collect-all/--hidden-import flags automatically
# from harness_designer's own installed dependency metadata, instead of a
# hand-maintained list of import names. A hand-maintained list is prone to
# exactly the bug that motivated this rewrite: a PyPI distribution name
# (what's in pyproject.toml, e.g. "beautifulsoup4") is frequently *not* the
# same as its actual import name (e.g. "bs4") — get it wrong, or simply
# forget to add a newly-introduced dependency, and PyInstaller silently
# fails to bundle it, surfacing only as a runtime ModuleNotFoundError in
# the frozen app.
#
# Uses only the stdlib (importlib.metadata) plus `packaging` (already a
# build-time dependency of this project, for its own wheel-tag computation
# in builder/wheel_build.py) — no setuptools anywhere in this path.

"""
PyInstaller flags for the third-party modules the application depends on.

The ``--collect-all`` / ``--hidden-import`` flags are resolved from the
installed dependency metadata of ``harness_designer`` itself instead of a
hand-maintained list of import names. A PyPI distribution name (for example
``beautifulsoup4``) is often not its import name (``bs4``), and a wrong or
forgotten entry makes PyInstaller silently leave the module out, which only
shows up as a ``ModuleNotFoundError`` in the frozen app.

Only the stdlib and ``packaging`` are used, so setuptools is not needed.
"""

import functools
import importlib.metadata
import importlib.util
import inspect
import logging
import os

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

# PySide6/shiboken6 already have their own dedicated PyInstaller hooks
# (Qt plugins, translations, QML, platform-specific deployment bits) that
# a blanket --collect-all would duplicate or fight with. harness_designer's
# own direct `import PySide6...` usage is already enough for PyInstaller's
# analysis phase to pull those hooks in; this walker should never emit
# flags for this family.
#
# apple_smi is a GPU/SoC vendor SMI binding, installed at runtime by
# dep_installer.py (see REQUIRED_PACKAGES there) for the same reason PySide6
# is: CI build machines have no GPU driver installed, so PyInstaller can't
# resolve the driver DLL it links against, and a module that "looks" bundled
# would actually be broken at runtime on the end-user's machine. nvapi and
# pyamd_adl don't have this problem (ctypes wrappers, dlopen on first use
# only) so they're ordinary bundled dependencies, not excluded here.
#
# Names are pre-canonicalized (packaging.utils.canonicalize_name: lowercased,
# separators normalized to '-').
_EXCLUDED_DISTRIBUTIONS = frozenset({
    'pyside6', 'pyside6-essentials', 'pyside6-addons', 'shiboken6',
    'apple-smi'})

# Folder and module names that mark test code, which is not bundled.
_TEST_COMPONENTS = frozenset(['test', 'tests', '_test', '_tests', 'testing'])


def _modules_on_disk(name):
    """
    List every module of an installed package without importing any of it.

    ``--collect-all`` finds a package's modules by importing it, so it leaves out
    everything below a package whose import raises: each plugin of the application
    (``RegisterPlugin`` only works inside the plugin loader), and a binding that
    probes for a driver the build machine does not have. Test code is skipped.

    :param name: Import name of the package.
    :type name: str

    :returns: The dotted names below ``name``, sorted. Empty when ``name`` is not a
              package.
    :rtype: list[str]
    """

    spec = importlib.util.find_spec(name)
    if spec is None or not spec.submodule_search_locations:
        return []

    modules = set()
    folders = [(path, name + '.') for path in spec.submodule_search_locations]

    while folders:
        folder, prefix = folders.pop()

        for entry in os.scandir(folder):
            if entry.is_dir(follow_symlinks=False):
                module = entry.name
                if not os.path.isfile(os.path.join(entry.path, '__init__.py')):
                    continue
            else:
                # None for anything that is not a source or compiled module
                module = inspect.getmodulename(entry.name)

            if module is None or not module.isidentifier():
                continue

            if module in _TEST_COMPONENTS or module in ('__init__', '__main__'):
                continue

            modules.add(prefix + module)

            if entry.is_dir(follow_symlinks=False):
                folders.append((entry.path, prefix + module + '.'))

    return sorted(modules)


def _distribution_to_import_names():
    """
    Map every installed distribution to the import names it provides.

    This inverts :func:`importlib.metadata.packages_distributions`. One
    distribution can provide several import names (PyYAML provides ``yaml`` and
    ``_yaml``; VTK provides ``vtk``, ``vtkmodules`` and many flat modules), so a
    one to one mapping cannot be assumed.

    Keys are canonicalized (PEP 503: lowercased, ``_`` and ``.`` collapsed to
    ``-``). Distribution names are reported here with their original casing
    (``PyOpenGL``), while names found by walking requirement strings must match
    them case-insensitively; a dict keyed by the raw names silently misses.

    :returns: Canonical distribution name to its list of import names.
    :rtype: dict[str, list[str]]
    """

    forward = {}
    for import_name, dist_names in importlib.metadata.packages_distributions().items():
        for dist_name in dist_names:
            forward.setdefault(canonicalize_name(dist_name), []).append(import_name)

    return forward


def _walk_distributions(name, seen):
    """
    Add a distribution and its whole dependency graph to ``seen``.

    Only requirements whose environment marker applies to this platform are
    followed. A requirement that is not installed (a dependency for another OS,
    or one behind an extra nobody asked for) is skipped silently. The
    distributions in ``_EXCLUDED_DISTRIBUTIONS`` are recorded but not walked.

    :param name: Distribution name to start from.
    :type name: str

    :param seen: Canonical names found so far. It is both the recursion guard and
                 the result, and is modified in place.
    :type seen: set[str]
    """

    key = canonicalize_name(name)
    if key in seen:
        return

    seen.add(key)

    if key in _EXCLUDED_DISTRIBUTIONS:
        return

    try:
        requires = importlib.metadata.requires(name) or []
    except importlib.metadata.PackageNotFoundError:
        return

    for req_str in requires:
        req = Requirement(req_str)
        if req.marker is not None and not req.marker.evaluate():
            continue

        _walk_distributions(req.name, seen)


@functools.cache
def _resolve_import_names():
    """
    Find every import name reachable from harness_designer's dependencies.

    Walking from the installed ``harness_designer`` distribution picks up every
    dependency declared in ``pyproject.toml`` (recorded as ``Requires-Dist``
    lines by :mod:`builder.wheel_build`) plus everything those depend on. A
    distribution with no known import name is assumed to be imported under its
    own name with ``-`` replaced by ``_``. Type stub packages (names ending in
    ``-stubs``) are left out because nothing imports them.

    The result is cached.

    :returns: The import names.
    :rtype: set[str]
    """

    distributions = set()
    _walk_distributions('harness_designer', distributions)

    dist_to_import = _distribution_to_import_names()

    import_names = set()
    for dist_name in distributions:
        if dist_name in _EXCLUDED_DISTRIBUTIONS:
            continue

        matches = dist_to_import.get(dist_name)
        if matches:
            import_names.update(matches)
        else:
            # packages_distributions() isn't always complete — some
            # installed packages lack top_level.txt and the RECORD-based
            # fallback doesn't always fill the gap either (confirmed: idna
            # has a proper idna/__init__.py yet doesn't show up in the
            # mapping in at least one environment tested against). Falling
            # back to the distribution name itself (already canonicalized:
            # lowercased, separators normalized) catches the common case
            # where the import name matches the distribution name outright.
            # If this guess is wrong, get_modules() reports it in the "not
            # importable" list below rather than it vanishing without a
            # trace the way a hand-maintained list's gaps would.
            import_names.add(dist_name.replace('-', '_'))

    # Stub packages (OCP ships "OCP-stubs" beside OCP itself) hold type hints
    # only: nothing imports them, so they stay out of the bundle.
    return {name for name in import_names if not name.endswith('-stubs')}


def get_modules():
    """
    Build the PyInstaller flags that bundle the third-party dependencies.

    Every resolved name is imported to decide the flag: ``--collect-all`` for a
    package and ``--hidden-import`` for a plain module. A name that raises
    something other than ``ModuleNotFoundError`` on import (typically a driver
    probe with no matching hardware on the build machine) is still bundled,
    since that says nothing about the end user's machine. Logging is disabled
    while importing, and a summary of the results is printed.

    :returns: The command line flags.
    :rtype: list[str]
    """

    import_names = _resolve_import_names()

    res = []
    existing = []
    missing = []
    load_failed = []

    # Some modules (e.g. matplotlib) initialise loggers on import whose
    # underlying stream has been detached by PyInstaller's build harness,
    # producing spurious "ValueError: underlying buffer has been detached"
    # tracebacks.  Silence all logging for the duration of the probe imports.
    logging.disable(logging.CRITICAL)
    try:
        for name in sorted(import_names):
            try:
                mod = __import__(name)
            except ModuleNotFoundError:
                missing.append(name)
                continue

            except Exception:
                # The package is installed but its import-time code raised
                # something other than ModuleNotFoundError — e.g. GPU
                # vendor SMI bindings (apple_smi) and
                # other hardware-probing libraries look for
                # a display driver's shared library at import time and
                # raise arbitrary errors (TypeError, KeyError, OSError...)
                # when no such GPU exists on this build machine. That
                # says nothing about whether the *end user's* machine has
                # the hardware, so still bundle it rather than silently
                # dropping it — use find_spec() instead of the failed
                # module object to decide package vs. plain module.
                load_failed.append(name)
                existing.append(name)
                spec = importlib.util.find_spec(name)
                if spec is not None and spec.submodule_search_locations:
                    res.append(f'--collect-all={name}')
                else:
                    res.append(f'--hidden-import={name}')
                continue

            existing.append(name)

            if mod.__file__ is None:
                cmd = [f'--hidden-import={mod.__name__}']
            elif '__init__' in mod.__file__:
                cmd = [f'--collect-all={mod.__name__}']
            else:
                cmd = [f'--hidden-import={mod.__name__}']

            res.extend(cmd)
    finally:
        logging.disable(logging.NOTSET)

    # the application itself, for its plugins, and whatever raised above
    for name in sorted({'harness_designer', *load_failed}):
        modules = _modules_on_disk(name)
        res.extend(f'--hidden-import={module}' for module in modules)
        print(f'{len(modules)} modules of {name} listed from disk')

    print(f'Resolved {len(import_names)} import name(s) from the installed dependency graph:')
    for name in sorted(import_names):
        print(f'  {name}')

    print(f'{len(existing)} of those actually importable in this environment:')
    for name in existing:
        print(f'  {name}')

    if load_failed:
        print(
            f'{len(load_failed)} of those raised on import (not ModuleNotFoundError) '
            'in this environment -- bundled anyway since the failure looks environmental '
            '(e.g. a hardware/driver probe with no matching device on this build machine):')

        for name in load_failed:
            print(f'  {name}')

    if missing:
        print(
            f'{len(missing)} resolved name(s) not importable here '
            '(expected for platform-conditional dependencies not installed on this OS):')

        for name in missing:
            print(f'  {name}')

    return res


def get_test_excludes():
    """
    Build ``--exclude-module`` flags for the test packages of the dependencies.

    A dotted name is excluded when one of its components is ``test``, ``tests``,
    ``_test``, ``_tests`` or ``testing``. PyInstaller has no wildcards, so the
    package folders are scanned on disk (nothing is imported) and every test
    package and every module inside it is listed, which also suppresses explicit
    hidden-import requests from built-in hooks. Names containing ``IPython`` are
    left in the bundle.

    :returns: The flags, sorted by module name.
    :rtype: list[str]
    """

    excludes = set()

    def _add_all(dir_path, prefix):
        """
        Add every module and sub-package under an identified test folder.

        :param dir_path: Test folder to list.
        :type dir_path: str

        :param prefix: Dotted name of ``dir_path`` with a trailing ``.``.
        :type prefix: str
        """

        try:
            entries = os.scandir(dir_path)
        except OSError:
            return

        for entry in entries:
            if entry.name.startswith('.'):
                continue

            if entry.is_dir(follow_symlinks=False):
                mod = prefix + entry.name
                excludes.add(mod)
                _add_all(entry.path, mod + '.')
            elif (
                entry.name.endswith('.py')
                and entry.name not in ('__init__.py', '__main__.py')
            ):
                excludes.add(prefix + entry.name[:-3])

    def _scan(dir_path, prefix):
        """
        Walk a package folder looking for test sub-folders.

        Only sub-folders that have an ``__init__.py`` are descended into.

        :param dir_path: Package folder to scan.
        :type dir_path: str

        :param prefix: Dotted name of the package with a trailing ``.``.
        :type prefix: str
        """

        try:
            entries = os.scandir(dir_path)
        except OSError:
            return

        for entry in entries:
            if entry.name.startswith('.') or not entry.is_dir(follow_symlinks=False):
                continue

            mod = prefix + entry.name

            if entry.name in _TEST_COMPONENTS:
                excludes.add(mod)
                _add_all(entry.path, mod + '.')
            elif os.path.isfile(os.path.join(entry.path, '__init__.py')):
                _scan(entry.path, mod + '.')

    for name in sorted(_resolve_import_names()):
        try:
            spec = importlib.util.find_spec(name)
        except (ModuleNotFoundError, ValueError):
            continue

        if spec is None or not spec.submodule_search_locations:
            continue

        for pkg_dir in spec.submodule_search_locations:
            _scan(pkg_dir, name + '.')

    return [f'--exclude-module={n}' for n in sorted(excludes) if 'IPython' not in n]
