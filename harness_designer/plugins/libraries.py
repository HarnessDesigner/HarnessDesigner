# © 2025-2026 Kevin G. Schlosser

"""Installing the libraries a plugin needs, into a folder inside the application's appdata directory.

Everything goes to one folder, ``<appdata>/plugin_libs``, which is APPENDED
to ``sys.path`` -- never put in front -- so a package the application itself
bundles always wins over a plugin's copy of it. See PLUGIN_DESIGN.md.

pip runs in this process and starts NO child process (the frozen
application's bundled ``python.exe`` has no standard library of its own, so a
``python -m pip`` subprocess would not work). That holds because only wheels
are installed (``--only-binary=:all:``, and a source folder / archive / VCS URL
is refused up front): a wheel is unpacked by pip itself, whereas building from
source makes pip start the build backend (and a build environment) as child
processes. Two other places pip starts one on its own are switched off while it
runs (see :func:`_no_child_processes`). Call :func:`ensure` from a worker
thread -- an install takes seconds to minutes.
"""

from collections.abc import Callable

import contextlib
import importlib
import importlib.util
import os
import sys
import threading

from .. import check_types as _check_types
from ..utils import paths as _paths


LIBS_DIR_NAME = 'plugin_libs'

# pip's own global state (and the patching in ``_no_child_processes``) is not thread-safe.
_install_lock = threading.Lock()


class Requirement:
    """One library a plugin needs. Subclass it and set the two class attributes::

        class GenAIRequirement(harness_designer.plugins.Requirement):
            import_name = 'google.genai'
            package = 'google-genai>=1.0'

    ``import_name`` is the dotted name the plugin imports it by (used to find
    out whether it is installed). ``package`` is what pip is given: a name, a
    version spec, or a path to a ``.whl`` file (only wheels can be installed); a
    relative path is taken from the plugin's folder if it exists there.
    """

    import_name = ''
    package = ''

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)

        if not isinstance(cls.import_name, str) or not cls.import_name:
            raise TypeError(f'{cls.__name__}.import_name must be a non-empty string')

        for part in cls.import_name.split('.'):
            if not part.isidentifier():
                raise TypeError(f'{cls.__name__}.import_name {cls.import_name!r} is not a dotted Python name')

        if not isinstance(cls.package, str) or not cls.package.strip():
            raise TypeError(f'{cls.__name__}.package must be a non-empty string')

    @classmethod
    @_check_types.do
    def spec(cls, base_dir: str) -> str:
        """What to hand pip: ``package``, or its absolute path when it names a file or folder inside ``base_dir``."""

        package = cls.package.strip()

        if base_dir:
            candidate = os.path.join(base_dir, package)

            if os.path.exists(candidate):
                return os.path.abspath(candidate)

        return package


class LibraryInstallError(Exception):
    """A library could not be installed; the message is fit to show the user."""

    @_check_types.do
    def __init__(self, message: str, requirements: list[type[Requirement]]):
        super().__init__(message)
        self.requirements = requirements


@_check_types.do
def libs_dir() -> str:
    """The folder plugin libraries are installed into (created if needed)."""

    path = os.path.join(_paths.get_appdata(), LIBS_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


@_check_types.do
def add_to_path() -> str:
    """Put :func:`libs_dir` at the END of ``sys.path`` (once); returns it."""

    path = libs_dir()

    if path not in sys.path:
        sys.path.append(path)
        importlib.invalidate_caches()

    return path


@_check_types.do
def is_installed(import_name: str) -> bool:
    """``True`` if ``import_name`` (dotted) can be imported; nothing is imported to find out, except its parents."""

    add_to_path()

    if import_name in sys.modules:
        return True

    try:
        return importlib.util.find_spec(import_name) is not None
    except (ImportError, ValueError):
        # A missing parent package raises ModuleNotFoundError (an ImportError).
        return False


@_check_types.do
def missing(requirements: list[type[Requirement]]) -> list[type[Requirement]]:
    """The requirements whose ``import_name`` cannot be imported right now."""

    return [req for req in requirements if not is_installed(req.import_name)]


_VCS_PREFIXES = ('git+', 'hg+', 'svn+', 'bzr+')


@_check_types.do
def _check_specs(specs: list[str]) -> None:
    """Refuse anything pip could only install by starting a child process.

    A wheel (a name from the index, a ``.whl`` file or a ``.whl`` URL) installs
    inside this process. A source folder, a source archive or a VCS URL has to
    be built by a build backend (or git), and pip runs those as child
    processes, which the frozen application cannot do.
    """

    for spec in specs:
        if spec.lower().startswith(_VCS_PREFIXES):
            raise LibraryInstallError(f'{spec!r} is a version control URL; only wheels can be installed', [])

        if os.path.exists(spec) and not (os.path.isfile(spec) and spec.lower().endswith('.whl')):
            raise LibraryInstallError(
                f'{spec!r} is not a wheel (.whl); a plugin can only ship a wheel, source has to be built by a child process',
                []
            )


@contextlib.contextmanager
def _no_child_processes():
    """Switch off the places pip itself would start a child process on a plain wheel install.

    * the user-agent probe (``platform`` runs ``ver`` on Windows, and ``rustc --version`` if rustc is on PATH);
    * the ``keyring`` command-line fallback for credentials.
    """

    from pip._internal.network import session as pip_session

    original_agent = getattr(pip_session, 'user_agent', None)
    original_keyring = os.environ.get('PIP_KEYRING_PROVIDER')

    if original_agent is not None:
        pip_session.user_agent = lambda: 'pip'

    os.environ['PIP_KEYRING_PROVIDER'] = 'disabled'

    try:
        yield
    finally:
        if original_agent is not None:
            pip_session.user_agent = original_agent

        if original_keyring is None:
            os.environ.pop('PIP_KEYRING_PROVIDER', None)
        else:
            os.environ['PIP_KEYRING_PROVIDER'] = original_keyring


@_check_types.do
def _run_pip(specs: list[str]) -> int:
    # Imported here on purpose: pip is slow to import and only needed now.
    from pip._internal.cli.main import main as pip_main

    # In this process, with no child process: ``--only-binary=:all:`` means
    # nothing (the library or any of its dependencies) is ever built from
    # source, and a wheel installs by plain file copying. The interpreter
    # path therefore does not matter (no ``sys.executable`` swap needed in
    # the frozen app, unlike builder/scripts/bootstrap.py).
    with _no_child_processes():
        return int(pip_main([
            'install',
            '--target', libs_dir(),
            '--quiet',
            '--disable-pip-version-check',
            '--no-input',
            '--only-binary=:all:',
            *specs
        ]))


@_check_types.do
def ensure(
    requirements: list[type[Requirement]],
    base_dir: str,
    progress: Callable[[str], None] | None = None
) -> list[type[Requirement]]:
    """Install whichever of ``requirements`` cannot be imported yet.

    All the missing ones go to a single pip call. Afterwards every one of
    them must import, otherwise the ``import_name`` is wrong.

    :param base_dir: The plugin's folder, to resolve a relative ``package`` path.
    :param progress: Called with a short status line before the install starts.
    :returns: The requirements that were installed (empty if none was needed).
    :raises LibraryInstallError: pip failed, or a library still does not import.
    """

    add_to_path()

    with _install_lock:
        # Another thread may have installed them while this one waited.
        needed = missing(requirements)

        if not needed:
            return []

        specs = [req.spec(base_dir) for req in needed]
        _check_specs(specs)

        if progress is not None:
            progress('Installing ' + ', '.join(specs))

        exit_code = _run_pip(specs)
        importlib.invalidate_caches()
        still_missing = missing(needed)

    if exit_code != 0:
        raise LibraryInstallError(
            f'pip could not install {", ".join(specs)} (exit code {exit_code}); the reason is in the log',
            needed
        )

    if still_missing:
        names = ', '.join(req.import_name for req in still_missing)
        raise LibraryInstallError(
            f'installed {", ".join(specs)}, but {names} cannot be imported -- is "import_name" right?',
            still_missing
        )

    return needed
