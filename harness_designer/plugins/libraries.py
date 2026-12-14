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
    """
    One library a plugin needs.

    Subclass it and set the two class attributes::

        class GenAIRequirement(harness_designer.plugins.Requirement):
            import_name = 'google.genai'
            package = 'google-genai>=1.0'

    * import_name: Dotted name the plugin imports the library by, used to find
                   out whether it is installed.
    * package: What pip is given: a name, a version spec, or a path to a
               ``.whl`` file (only wheels can be installed). A relative path is
               taken from the plugin's folder if it exists there.
    """

    import_name = ''
    package = ''

    def __init_subclass__(cls, **kwargs):
        """
        Validate a subclass's class attributes as it is created.

        :param kwargs: Class keyword arguments, passed on to ``super()``.

        :raises TypeError: If ``import_name`` is not a non-empty dotted Python
                           name or ``package`` is not a non-empty string.
        """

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
        """
        Return what to hand pip for this requirement.

        :param base_dir: The plugin's folder; may be empty.
        :type base_dir: str

        :returns: ``package``, or its absolute path when it names a file or
                  folder inside *base_dir*.
        :rtype: str
        """

        package = cls.package.strip()

        if base_dir:
            candidate = os.path.join(base_dir, package)

            if os.path.exists(candidate):
                return os.path.abspath(candidate)

        return package


class LibraryInstallError(Exception):
    """
    A library could not be installed.

    The message is fit to show the user. ``requirements`` holds the requirements
    that were being installed, and is empty when a spec was refused up front.
    """

    @_check_types.do
    def __init__(self, message: str, requirements: list[type[Requirement]]):
        """
        Store the message and the requirements that failed.

        :param message: Text to show the user.
        :type message: str

        :param requirements: Requirement classes the failure is about.
        :type requirements: list[type[Requirement]]
        """

        super().__init__(message)
        self.requirements = requirements


@_check_types.do
def libs_dir() -> str:
    """
    Return the folder plugin libraries are installed into.

    The folder is created if needed.

    :returns: Path of ``<appdata>/plugin_libs``.
    :rtype: str
    """

    path = os.path.join(_paths.get_appdata(), LIBS_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


@_check_types.do
def add_to_path() -> str:
    """
    Put the plugin library folder at the end of ``sys.path``.

    It is appended only once, and never put in front, so a package the
    application itself bundles always wins over a plugin's copy of it.

    :returns: The folder that :func:`libs_dir` returns.
    :rtype: str
    """

    path = libs_dir()

    if path not in sys.path:
        sys.path.append(path)
        importlib.invalidate_caches()

    return path


@_check_types.do
def is_installed(import_name: str) -> bool:
    """
    Whether a module can be imported.

    Nothing is imported to find out, except the module's parent packages.

    :param import_name: Dotted module name.
    :type import_name: str

    :returns: ``True`` if the module is loaded already or can be found.
    :rtype: bool
    """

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
    """
    Return the requirements that cannot be imported right now.

    :param requirements: Requirement classes to check.
    :type requirements: list[type[Requirement]]

    :returns: Those whose ``import_name`` cannot be found.
    :rtype: list[type[Requirement]]
    """

    return [req for req in requirements if not is_installed(req.import_name)]


_VCS_PREFIXES = ('git+', 'hg+', 'svn+', 'bzr+')


@_check_types.do
def _check_specs(specs: list[str]) -> None:
    """
    Refuse anything pip could only install by starting a child process.

    A wheel (a name from the index, a ``.whl`` file or a ``.whl`` URL) installs
    inside this process. A source folder, a source archive or a VCS URL has to
    be built by a build backend (or git), and pip runs those as child processes,
    which the frozen application cannot do.

    :param specs: What pip is about to be given.
    :type specs: list[str]

    :raises LibraryInstallError: If a spec is a version control URL, or names an
                                 existing path that is not a ``.whl`` file.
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
    """
    Stop pip from starting child processes on a plain wheel install.

    While the block runs these two are switched off:

    * the user-agent probe: ``platform`` runs ``ver`` on Windows, and
                            ``rustc --version`` if rustc is on PATH.
    * the ``keyring`` command-line fallback for credentials.

    Both are restored afterwards. This is a context manager.

    :returns: A context manager that yields nothing.
    :rtype: Iterator[None]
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
    """
    Run one ``pip install`` in this process, into the plugin library folder.

    No child process is started: ``--only-binary=:all:`` means nothing (the
    library or any of its dependencies) is ever built from source, and a wheel
    installs by plain file copying. The interpreter path therefore does not
    matter (no ``sys.executable`` swap is needed in the frozen app, unlike
    ``builder/scripts/bootstrap.py``).

    :param specs: Requirements to install, as pip arguments.
    :type specs: list[str]

    :returns: pip's exit code.
    :rtype: int
    """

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
    """
    Install whichever requirements cannot be imported yet.

    All the missing ones go to a single pip call. Afterwards every one of them
    must import, otherwise the ``import_name`` is wrong. Installs are serialised
    by a lock. An install takes seconds to minutes, so call this from a worker
    thread.

    :param requirements: Requirement classes the plugin needs.
    :type requirements: list[type[Requirement]]

    :param base_dir: The plugin's folder, to resolve a relative ``package``
                     path.
    :type base_dir: str

    :param progress: Called with a short status line before the install starts.
    :type progress: Callable[[str], None] | None

    :returns: The requirements that were installed, empty if none was needed.
    :rtype: list[type[Requirement]]

    :raises LibraryInstallError: If a spec is refused, pip fails, or a library
                                 still does not import.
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
