# © 2025-2026 Kevin G. Schlosser

"""Installing the libraries a plugin needs, into a folder inside the application's appdata directory.

Everything goes to one folder, ``<appdata>/plugin_libs``, which is APPENDED
to ``sys.path`` -- never put in front -- so a package the application itself
bundles always wins over a plugin's copy of it. See PLUGIN_DESIGN.md.

An install has two steps: pip DOWNLOADS the wheels (``pip download``) and this
module unpacks them into the folder itself. ``pip install`` must not be run in
this process, for three reasons:

* it adds an import audit hook that cannot be taken out again, so every later
  import in the whole application warns, and raises from pip 26.3 on;
* with ``--target`` it skips any folder that is there already, which drops the
  files of a package sharing a namespace folder (``google``) with another one;
* it MOVES what it installed out of a private temporary folder, and the
  private permissions go along: what was installed while the application ran
  as administrator cannot be read in a normal run.

pip runs in this process and starts NO child process (the frozen
application's bundled ``python.exe`` has no standard library of its own, so a
``python -m pip`` subprocess would not work). That holds because only wheels
are downloaded (``--only-binary=:all:``, and a source folder / archive / VCS
URL is refused up front): building from source makes pip start the build
backend (and a build environment) as child processes. Two other places pip
starts one on its own are switched off while it runs (see
:func:`_no_child_processes`).

A file that is in use cannot be replaced. When an install would replace a
library that is imported already, the downloaded wheels are kept and unpacked
at the next start, before the folder goes on ``sys.path``.

Call :func:`ensure` from a worker thread -- an install takes seconds to minutes.
"""

from collections.abc import Callable

import contextlib
import csv
import importlib
import importlib.util
import os
import shutil
import sys
import threading
import time
import zipfile

from .. import check_types as _check_types
from ..utils import paths as _paths


LIBS_DIR_NAME = 'plugin_libs'

# Downloaded wheels wait here: in "download" while pip fetches them, in
# "waiting-<time>" when they can only be unpacked after a restart.
WHEELS_DIR_NAME = 'plugin_wheels'
_DOWNLOAD_NAME = 'download'
_WAITING_PREFIX = 'waiting-'

# pip's own global state (and the patching in ``_no_child_processes``) is not thread-safe.
_install_lock = threading.Lock()
_path_lock = threading.Lock()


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
def _wheels_dir() -> str:
    """
    Return the folder downloaded wheels are kept in, creating it if needed.

    :returns: Path of ``<appdata>/plugin_wheels``.
    :rtype: str
    """

    path = os.path.join(_paths.get_appdata(), WHEELS_DIR_NAME)
    os.makedirs(path, exist_ok=True)
    return path


@_check_types.do
def add_to_path() -> str:
    """
    Put the plugin library folder at the end of ``sys.path``.

    It is appended only once, and never put in front, so a package the
    application itself bundles always wins over a plugin's copy of it.

    Before it goes on the path, installs that were waiting for a restart are
    finished: nothing can have been imported from the folder yet, so none of
    its files is in use.

    :returns: The folder that :func:`libs_dir` returns.
    :rtype: str
    """

    path = libs_dir()

    with _path_lock:
        if path not in sys.path:
            _finish_waiting_installs(path)
            sys.path.append(path)
            importlib.invalidate_caches()

    return path


@_check_types.do
def _finish_waiting_installs(libs: str) -> None:
    """
    Unpack the wheels that an earlier run could not.

    :param libs: The plugin library folder.
    :type libs: str
    """

    wheels_dir = _wheels_dir()

    # Sorted by name is oldest first: the names end in the time they were made.
    for name in sorted(os.listdir(wheels_dir)):
        if not name.startswith(_WAITING_PREFIX):
            continue

        folder = os.path.join(wheels_dir, name)

        for wheel in _wheel_files(folder):
            _unpack(wheel, libs)

        shutil.rmtree(folder)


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
def missing(requirements: list[type[Requirement]] | tuple[type[Requirement], ...]) -> list[type[Requirement]]:
    """
    Return the requirements that cannot be imported right now.

    :param requirements: Requirement classes to check.
    :type requirements: list[type[Requirement]] | tuple[type[Requirement], ...]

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
def _run_pip(arguments: list[str]) -> int:
    """
    Run one ``pip download`` in this process.

    No child process is started: ``--only-binary=:all:`` means nothing (the
    library or any of its dependencies) is ever built from source. The
    interpreter path therefore does not matter (no ``sys.executable`` swap is
    needed in the frozen app, unlike ``builder/scripts/bootstrap.py``).

    :param arguments: Where to download to and what, as pip arguments.
    :type arguments: list[str]

    :returns: pip's exit code.
    :rtype: int
    """

    # Imported here on purpose: pip is slow to import and only needed now.
    from pip._internal.cli.main import main as pip_main

    with _no_child_processes():
        return int(pip_main([
            'download',
            '--quiet',
            '--disable-pip-version-check',
            '--no-input',
            '--only-binary=:all:',
            *arguments
        ]))


@_check_types.do
def _download(specs: list[str], libs: str) -> tuple[int, str]:
    """
    Download the wheels for *specs* and everything they depend on.

    Versions that are installed already are asked for again where the new
    requirements allow it, because other plugins use them. Only when that does
    not resolve are newer ones accepted.

    :param specs: Requirements, as pip arguments.
    :type specs: list[str]

    :param libs: The plugin library folder.
    :type libs: str

    :returns: pip's exit code and the folder the wheels are in.
    :rtype: tuple[int, str]
    """

    folder = os.path.join(_wheels_dir(), _DOWNLOAD_NAME)

    # Left behind when the application was closed in the middle of a download.
    if os.path.isdir(folder):
        shutil.rmtree(folder)

    os.makedirs(folder)

    # "<name>-<version>.dist-info" -> "<name>==<version>"
    installed = [
        name.removesuffix('.dist-info').replace('-', '==')
        for name in os.listdir(libs)
        if name.endswith('.dist-info') and _is_complete(libs, name)
    ]
    constraints = os.path.join(folder, 'installed.txt')

    with open(constraints, 'w', encoding='utf-8') as file:
        file.write('\n'.join(installed))

    wanted = ['--dest', folder, *specs]

    # When the installed versions do not fit, pip logs why and the second call settles it.
    if installed and _run_pip(['--constraint', constraints, *wanted]) == 0:
        return 0, folder

    return _run_pip(wanted), folder


@_check_types.do
def _wheel_files(folder: str) -> list[str]:
    """
    Return the paths of the wheels in *folder*.

    :param folder: A folder of downloaded wheels.
    :type folder: str

    :returns: Paths of its ``.whl`` files.
    :rtype: list[str]
    """

    return [os.path.join(folder, name) for name in sorted(os.listdir(folder)) if name.endswith('.whl')]


@_check_types.do
def _dist_info(wheel: str, archive: zipfile.ZipFile) -> str:
    """
    Return the name of a wheel's ``<name>-<version>.dist-info`` folder.

    :param wheel: Path of the wheel, for the error text.
    :type wheel: str

    :param archive: The opened wheel.
    :type archive: zipfile.ZipFile

    :returns: The folder's name.
    :rtype: str

    :raises LibraryInstallError: If the wheel has none.
    """

    for member in archive.namelist():
        top = member.split('/', 1)[0]

        if top.endswith('.dist-info'):
            return top

    raise LibraryInstallError(f'{wheel} is not a wheel: it has no .dist-info folder', [])


@_check_types.do
def _project(dist_info: str) -> str:
    """
    Return the project name of a ``<name>-<version>.dist-info`` folder, spelled one way.

    :param dist_info: The folder's name.
    :type dist_info: str

    :returns: The name in lower case, with ``_`` for ``-`` and ``.``.
    :rtype: str
    """

    name = dist_info.removesuffix('.dist-info').rsplit('-', 1)[0]
    return name.lower().replace('-', '_').replace('.', '_')


@_check_types.do
def _versions_of(libs: str, dist_info: str) -> list[str]:
    """
    Return the ``.dist-info`` folders *libs* holds for the same project as *dist_info*.

    :param libs: The plugin library folder.
    :type libs: str

    :param dist_info: A ``.dist-info`` folder name.
    :type dist_info: str

    :returns: Every installed version of the project, its own included.
    :rtype: list[str]
    """

    project = _project(dist_info)
    return [name for name in os.listdir(libs) if name.endswith('.dist-info') and _project(name) == project]


@_check_types.do
def _inside(libs: str, relative: str) -> str | None:
    """
    Turn a path relative to the library folder into a full one.

    :param libs: The plugin library folder.
    :type libs: str

    :param relative: A path from a wheel or from a ``RECORD``.
    :type relative: str

    :returns: The full path, or ``None`` if it leads out of *libs*.
    :rtype: str | None
    """

    root = os.path.normpath(libs)
    path = os.path.normpath(os.path.join(root, relative))

    if path.startswith(root + os.sep):
        return path

    return None


@_check_types.do
def _installed_files(libs: str, dist_info: str) -> list[str]:
    """
    Return the files a distribution's ``RECORD`` lists.

    :param libs: The plugin library folder.
    :type libs: str

    :param dist_info: The distribution's ``.dist-info`` folder name.
    :type dist_info: str

    :returns: Full paths inside *libs*; empty if there is no ``RECORD``.
    :rtype: list[str]
    """

    record = os.path.join(libs, dist_info, 'RECORD')

    if not os.path.isfile(record):
        return []

    with open(record, newline='', encoding='utf-8') as file:
        paths = [_inside(libs, row[0]) for row in csv.reader(file) if row]

    return [path for path in paths if path is not None]


@_check_types.do
def _is_complete(libs: str, dist_info: str) -> bool:
    """
    Whether a distribution is installed with every file it lists.

    :param libs: The plugin library folder.
    :type libs: str

    :param dist_info: The distribution's ``.dist-info`` folder name.
    :type dist_info: str

    :returns: ``True`` if its ``RECORD`` is there and so is everything in it.
    :rtype: bool
    """

    files = _installed_files(libs, dist_info)
    return bool(files) and all(os.path.isfile(path) for path in files)


@_check_types.do
def _in_use(libs: str, dist_info: str) -> bool:
    """
    Whether a module of a distribution has been imported.

    :param libs: The plugin library folder.
    :type libs: str

    :param dist_info: The distribution's ``.dist-info`` folder name.
    :type dist_info: str

    :returns: ``True`` if any of its files is the file of a loaded module.
    :rtype: bool
    """

    loaded = {
        os.path.normcase(os.path.normpath(module.__file__))
        for module in list(sys.modules.values())
        if getattr(module, '__file__', None)
    }

    return any(os.path.normcase(path) in loaded for path in _installed_files(libs, dist_info))


@_check_types.do
def _needs_restart(wheels: list[str], libs: str) -> bool:
    """
    Whether unpacking *wheels* would replace a library that is imported already.

    :param wheels: Paths of the downloaded wheels.
    :type wheels: list[str]

    :param libs: The plugin library folder.
    :type libs: str

    :returns: ``True`` if they can only be unpacked at the next start.
    :rtype: bool
    """

    for wheel in wheels:
        with zipfile.ZipFile(wheel) as archive:
            dist_info = _dist_info(wheel, archive)

        if _is_complete(libs, dist_info):
            continue

        if any(_in_use(libs, name) for name in _versions_of(libs, dist_info)):
            return True

    return False


@_check_types.do
def _remove(libs: str, dist_info: str) -> None:
    """
    Delete an installed distribution.

    :param libs: The plugin library folder.
    :type libs: str

    :param dist_info: The distribution's ``.dist-info`` folder name.
    :type dist_info: str
    """

    root = os.path.normpath(libs)
    folders = set()

    for path in _installed_files(libs, dist_info):
        if os.path.isfile(path):
            os.remove(path)

        folder = os.path.dirname(path)

        while folder != root:
            folders.add(folder)
            folder = os.path.dirname(folder)

    shutil.rmtree(os.path.join(libs, dist_info))

    # The longest paths first, so a folder is emptied before its parent is looked at.
    for folder in sorted(folders, key=len, reverse=True):
        if not os.path.isdir(folder):
            continue

        shutil.rmtree(os.path.join(folder, '__pycache__'), ignore_errors=True)

        if not os.listdir(folder):
            os.rmdir(folder)


@_check_types.do
def _target_of(member: str) -> str | None:
    """
    Where a file in a wheel goes, relative to the library folder.

    :param member: The file's path inside the wheel.
    :type member: str

    :returns: The relative path, or ``None`` for what a library does not need
              (scripts, headers and data files).
    :rtype: str | None
    """

    parts = member.split('/')

    if not parts[0].endswith('.data'):
        return member

    if len(parts) > 2 and parts[1] in ('purelib', 'platlib'):
        return '/'.join(parts[2:])

    return None


@_check_types.do
def _unpack(wheel: str, libs: str) -> None:
    """
    Install one wheel into the library folder, unless it is there already.

    Folders are merged, so packages that share a namespace folder keep each
    other's files, and every file is created here, so it gets the library
    folder's permissions. Another version of the same project is removed first.

    :param wheel: Path of the wheel.
    :type wheel: str

    :param libs: The plugin library folder.
    :type libs: str

    :raises LibraryInstallError: If a file of the wheel would land outside *libs*.
    """

    with zipfile.ZipFile(wheel) as archive:
        dist_info = _dist_info(wheel, archive)

        if _is_complete(libs, dist_info):
            return

        for name in _versions_of(libs, dist_info):
            _remove(libs, name)

        record = f'{dist_info}/RECORD'
        written = []

        for member in archive.infolist():
            relative = _target_of(member.filename)

            if member.is_dir() or relative is None or relative == record:
                continue

            path = _inside(libs, relative)

            if path is None:
                raise LibraryInstallError(
                    f'{wheel} holds a file that would land outside {libs}: {member.filename}', []
                )

            os.makedirs(os.path.dirname(path), exist_ok=True)

            with archive.open(member) as source, open(path, 'wb') as target:
                shutil.copyfileobj(source, target)

            written.append(relative)

    # Written last: it lists what to remove later, and marks the install as complete.
    with open(os.path.join(libs, dist_info, 'RECORD'), 'w', newline='', encoding='utf-8') as file:
        csv.writer(file).writerows([relative, '', ''] for relative in [*written, record])


@_check_types.do
def ensure(
    requirements: list[type[Requirement]] | tuple[type[Requirement], ...],
    base_dir: str,
    progress: Callable[[str], None] | None = None
) -> list[type[Requirement]]:
    """
    Install whichever requirements cannot be imported yet.

    All the missing ones go to a single pip download, so that their versions
    are chosen together. Afterwards every one of them must import, otherwise
    the ``import_name`` is wrong. Installs are serialised by a lock. An install
    takes seconds to minutes, so call this from a worker thread.

    :param requirements: Requirement classes the plugin needs.
    :type requirements: list[type[Requirement]] | tuple[type[Requirement], ...]

    :param base_dir: The plugin's folder, to resolve a relative ``package``
                     path.
    :type base_dir: str

    :param progress: Called with a short status line before the install starts.
    :type progress: Callable[[str], None] | None

    :returns: The requirements that were installed, empty if none was needed.
    :rtype: list[type[Requirement]]

    :raises LibraryInstallError: If a spec is refused, pip fails, the files
                                 cannot be written, the install has to wait
                                 for a restart, or a library still does not
                                 import.
    """

    libs = add_to_path()

    with _install_lock:
        # Another thread may have installed them while this one waited.
        needed = missing(requirements)

        if not needed:
            return []

        specs = [req.spec(base_dir) for req in needed]
        _check_specs(specs)

        if progress is not None:
            progress('Installing ' + ', '.join(specs))

        exit_code, folder = _download(specs, libs)

        if exit_code != 0:
            shutil.rmtree(folder)
            raise LibraryInstallError(
                f'pip could not download {", ".join(specs)} (exit code {exit_code}); the reason is in the log',
                needed
            )

        wheels = _wheel_files(folder)

        if _needs_restart(wheels, libs):
            os.rename(folder, os.path.join(_wheels_dir(), f'{_WAITING_PREFIX}{time.time_ns()}'))
            raise LibraryInstallError(
                f'{", ".join(specs)} needs another version of a library that is in use; '
                'restart Harness Designer to finish installing it',
                needed
            )

        try:
            for wheel in wheels:
                _unpack(wheel, libs)
        except OSError as err:
            raise LibraryInstallError(f'could not write to {libs}: {err}', needed) from err

        shutil.rmtree(folder)
        importlib.invalidate_caches()
        still_missing = missing(needed)

    if still_missing:
        names = ', '.join(req.import_name for req in still_missing)
        raise LibraryInstallError(
            f'installed {", ".join(specs)}, but {names} cannot be imported -- is "import_name" right?',
            still_missing
        )

    return needed
