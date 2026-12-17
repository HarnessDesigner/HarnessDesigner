# © 2025-2026 Kevin G. Schlosser

"""Libraries from the Python installations on this computer, for scripts.

The application is frozen, so a script can only import what was bundled. When
the user turns it on (``Config.scripting.use_system_packages``), the
``site-packages`` folders of every installed Python that matches the
application's own Python are added to the END of ``sys.path``: a library the
application already has is always the one that gets imported.

"Matches" means the same extension module suffix (same minor version,
free-threading, operating system and processor), so compiled libraries load
too. Each candidate is run once to ask it where its libraries are.

No Qt in this module, and it does not read the settings itself.
"""

from typing import NamedTuple

import glob
import importlib
import importlib.machinery
import json
import os
import platform
import site
import subprocess
import sys
import sysconfig
import threading

from .. import check_types as _check_types

if sys.platform == 'win32':
    import winreg


# Where a candidate folder came from, which decides how far it is trusted to
# hold a Python that goes by the plain name "python".
_FROM_USER = 'user'
_FROM_PATH = 'path'
_FROM_KNOWN = 'known'

_PROBE_TIMEOUT = 15.0

# Run by each candidate. It prints one line of JSON.
_PROBE = '''
import importlib.machinery, json, platform, site, sys

paths = []
if sys.prefix == sys.base_prefix:
    paths.append(site.getusersitepackages())

paths.extend(site.getsitepackages())
print(json.dumps({'version': list(sys.version_info[:3]),
                  'suffix': importlib.machinery.EXTENSION_SUFFIXES[0],
                  'machine': platform.machine(),
                  'paths': paths}))
'''

_lock = threading.Lock()

# The sys.path entries this module added.
_added: list[str] = []

# The extra locations the current entries were found with; None when nothing
# has been searched for.
_searched: tuple[str, ...] | None = None

_installations: list["Installation"] = []


class Installation(NamedTuple):
    """
    A Python installation whose libraries can be used.

    * ``executable``: The interpreter that was asked.
    * ``version``: Major, minor and patch version.
    * ``site_packages``: Its library folders that exist, in search order.
    """

    executable: str
    version: tuple[int, ...]
    site_packages: tuple[str, ...]


@_check_types.do
def _key(path: str) -> str:
    """
    Return a path in a form that can be compared.

    :param path: Any path.
    :type path: str

    :returns: The absolute path, lower case where the file system ignores case.
    :rtype: str
    """

    return os.path.normcase(os.path.abspath(path))


@_check_types.do
def version_name() -> str:
    """
    Return the Python version that is searched for, such as ``3.14t``.

    :returns: Major and minor version, with ``t`` for free-threaded.
    :rtype: str
    """

    name = f'{sys.version_info.major}.{sys.version_info.minor}'
    if sysconfig.get_config_var('Py_GIL_DISABLED'):
        name += 't'

    return name


@_check_types.do
def _expand(*parts: str) -> list[str]:
    """
    Return the folders that match a path pattern.

    The first part is taken literally; ``*`` works in the others.

    :param parts: Path parts, the first one being a real folder.
    :type parts: str

    :returns: The matching folders.
    :rtype: list[str]
    """

    if not parts[0]:
        return []

    pattern = os.path.join(glob.escape(parts[0]), *parts[1:])

    return sorted(glob.glob(pattern), reverse=True)


@_check_types.do
def _registry_folders() -> list[str]:
    """
    Return the install folders Windows Pythons registered (PEP 514).

    :returns: The folders.
    :rtype: list[str]
    """

    folders: list[str] = []
    access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r'Software\Python', 0, access) as root:
                for company_index in range(winreg.QueryInfoKey(root)[0]):
                    company = winreg.EnumKey(root, company_index)
                    with winreg.OpenKey(root, company, 0, access) as company_key:
                        for tag_index in range(winreg.QueryInfoKey(company_key)[0]):
                            tag = winreg.EnumKey(company_key, tag_index)
                            try:
                                folder = winreg.QueryValue(company_key, tag + r'\InstallPath')
                            except OSError:
                                continue

                            if folder:
                                folders.append(folder)
        except OSError:
            continue

    return folders


@_check_types.do
def _windows_folders() -> list[str]:
    """
    Return the places Python is usually installed on Windows.

    :returns: The folders.
    :rtype: list[str]
    """

    home = os.path.expanduser('~')
    local = os.environ.get('LOCALAPPDATA', '')
    roaming = os.environ.get('APPDATA', '')
    program_files = os.environ.get('ProgramFiles', '')
    drive = os.environ.get('SystemDrive', 'C:') + os.sep

    folders = _registry_folders()
    folders.extend(_expand(local, 'Programs', 'Python', '*'))
    # the Python install manager
    folders.extend(_expand(local, 'Python', '*'))
    folders.extend(_expand(program_files, 'Python*'))
    folders.extend(_expand(drive, 'Python*'))
    folders.extend(_expand(roaming, 'uv', 'python', '*'))
    folders.extend(_expand(home, '.pyenv', 'pyenv-win', 'versions', '*'))
    folders.extend(_expand(home, 'scoop', 'apps', 'python*', 'current'))

    for distribution in ('miniconda3', 'anaconda3', 'miniforge3', 'mambaforge'):
        folders.extend(_expand(home, distribution))
        folders.extend(_expand(home, distribution, 'envs', '*'))

    return folders


@_check_types.do
def _posix_folders() -> list[str]:
    """
    Return the places Python is usually installed on macOS and Linux.

    An application started from the desktop may have a very short ``PATH``, so
    these are searched as well.

    :returns: The folders.
    :rtype: list[str]
    """

    home = os.path.expanduser('~')

    if sys.platform == 'darwin':
        folders = _expand('/Library/Frameworks', 'PythonT.framework', 'Versions', '*', 'bin')
        folders.extend(_expand('/Library/Frameworks', 'Python.framework', 'Versions', '*', 'bin'))
        folders.extend(['/opt/homebrew/bin', '/opt/homebrew/opt/python-freethreading/bin',
                        '/usr/local/bin', '/usr/local/opt/python-freethreading/bin', '/opt/local/bin'])
    else:
        folders = ['/usr/local/bin', '/usr/bin']
        folders.extend(_expand('/opt', 'python*', 'bin'))
        folders.extend(_expand('/opt', 'python', '*', 'bin'))

    folders.append(os.path.join(home, '.local', 'bin'))

    pyenv = os.environ.get('PYENV_ROOT', os.path.join(home, '.pyenv'))
    folders.extend(_expand(pyenv, 'versions', '*', 'bin'))

    data = os.environ.get('XDG_DATA_HOME', os.path.join(home, '.local', 'share'))
    uv = os.environ.get('UV_PYTHON_INSTALL_DIR', os.path.join(data, 'uv', 'python'))
    folders.extend(_expand(uv, '*', 'bin'))

    for distribution in ('miniconda3', 'anaconda3', 'miniforge3', 'mambaforge'):
        folders.extend(_expand(home, distribution, 'bin'))
        folders.extend(_expand(home, distribution, 'envs', '*', 'bin'))

    return folders


@_check_types.do
def _candidates(extra_locations: list[str]) -> list[tuple[str, bool]]:
    """
    Return the interpreters worth asking.

    :param extra_locations: Folders the user named.
    :type extra_locations: list[str]

    :returns: Executable path and whether the user named its folder, the user's
              first.
    :rtype: list[tuple[str, bool]]
    """

    folders: list[tuple[str, str]] = []

    for location in extra_locations:
        folders.append((location, _FROM_USER))
        folders.append((os.path.join(location, 'bin'), _FROM_USER))
        folders.append((os.path.join(location, 'Scripts'), _FROM_USER))

    for folder in os.environ.get('PATH', '').split(os.pathsep):
        folders.append((folder.strip('"'), _FROM_PATH))

    if sys.platform == 'win32':
        folders.extend((folder, _FROM_KNOWN) for folder in _windows_folders())
        versioned = f'python{version_name()}.exe'
        plain = 'python.exe'
    else:
        folders.extend((folder, _FROM_KNOWN) for folder in _posix_folders())
        versioned = f'python{version_name()}'
        plain = 'python'

    library = f'python{version_name().replace(".", "")}.dll'

    candidates: list[tuple[str, bool]] = []
    seen: set[str] = set()

    for folder, source in folders:
        # A relative entry would depend on the working directory.
        if not os.path.isabs(folder):
            continue

        # Windows Store aliases: running one can offer to install Python.
        if sys.platform == 'win32' and 'windowsapps' in folder.lower():
            continue

        executable = os.path.join(folder, versioned)
        if not os.path.isfile(executable):
            executable = os.path.join(folder, plain)
            if not os.path.isfile(executable):
                continue

            has_library = sys.platform == 'win32' and os.path.isfile(os.path.join(folder, library))
            if source != _FROM_USER and not has_library:
                continue

        key = _key(executable)
        if key not in seen:
            seen.add(key)
            candidates.append((executable, source == _FROM_USER))

    return candidates


@_check_types.do
def _child_environment() -> dict[str, str]:
    """
    Return the environment another Python is run in.

    A frozen application points the library search path at its own bundled
    libraries on macOS and Linux; another program must not get that.

    :returns: The environment.
    :rtype: dict[str, str]
    """

    environment = dict(os.environ)

    for name in ('LD_LIBRARY_PATH', 'DYLD_LIBRARY_PATH'):
        original = environment.get(name + '_ORIG')
        if original is not None:
            environment[name] = original
        elif getattr(sys, 'frozen', False):
            environment.pop(name, None)

    return environment


@_check_types.do
def _probe(executable: str) -> Installation | None:
    """
    Ask an interpreter what it is and where its libraries are.

    :param executable: The interpreter.
    :type executable: str

    :returns: The installation, or ``None`` when it cannot be run, does not
              match this Python, or has no library folder.
    :rtype: Installation | None
    """

    if sys.platform == 'win32':
        flags = subprocess.CREATE_NO_WINDOW
    else:
        flags = 0

    try:
        result = subprocess.run([executable, '-I', '-c', _PROBE], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env=_child_environment(), timeout=_PROBE_TIMEOUT,
                                creationflags=flags)
    except (OSError, subprocess.SubprocessError):
        return None

    if result.returncode != 0:
        return None

    try:
        info = json.loads(result.stdout.strip().splitlines()[-1])
        suffix = info['suffix']
        machine = info['machine']
        version = tuple(info['version'])
        paths = list(info['paths'])
    except (ValueError, IndexError, KeyError, TypeError):
        return None

    if suffix != importlib.machinery.EXTENSION_SUFFIXES[0]:
        return None

    # The suffix names the processor everywhere except on macOS.
    if sys.platform == 'darwin' and machine != platform.machine():
        return None

    folders: list[str] = []
    for path in paths:
        if os.path.basename(path) not in ('site-packages', 'dist-packages'):
            continue

        if os.path.isdir(path) and path not in folders:
            folders.append(path)

    if not folders:
        return None

    return Installation(executable, version, tuple(folders))


@_check_types.do
def find_installations(extra_locations: list[str]) -> list[Installation]:
    """
    Search this computer for Python installations that match this one.

    It runs each candidate, so it can take a second or so.

    :param extra_locations: Folders to search besides the usual places: a Python
                            installation or a virtual environment.
    :type extra_locations: list[str]

    :returns: What was found, in the order their libraries are searched: the
              user's locations first, then the newest version first.
    :rtype: list[Installation]
    """

    from_user: list[Installation] = []
    others: list[Installation] = []
    seen: set[tuple[str, ...]] = set()

    for executable, named_by_user in _candidates(extra_locations):
        installation = _probe(executable)
        if installation is None:
            continue

        # One installation can be reached through several links.
        key = tuple(_key(path) for path in installation.site_packages)
        if key in seen:
            continue

        seen.add(key)

        if named_by_user:
            from_user.append(installation)
        else:
            others.append(installation)

    others.sort(key=_version_of, reverse=True)

    return from_user + others


@_check_types.do
def _version_of(installation: Installation) -> tuple[int, ...]:
    """
    Return the version of an installation, for sorting.

    :param installation: The installation.
    :type installation: Installation

    :returns: Its version.
    :rtype: tuple[int, ...]
    """

    return installation.version


@_check_types.do
def _remove_paths() -> None:
    """
    Take the added folders off ``sys.path`` again.

    The caller holds the lock.
    """

    for path in _added:
        if path in sys.path:
            sys.path.remove(path)

        sys.path_importer_cache.pop(path, None)

    _added.clear()


@_check_types.do
def _add_paths(installations: list[Installation]) -> None:
    """
    Put the library folders at the end of ``sys.path``.

    ``site.addsitedir`` is used so ``.pth`` files are honoured (editable
    installs, pywin32). A ``.pth`` file may put something at the front of the
    path, so everything that was added is moved to the end.

    The caller holds the lock.

    :param installations: Where the folders come from.
    :type installations: list[Installation]
    """

    before = list(sys.path)
    known = {_key(path) for path in before}

    try:
        for installation in installations:
            for folder in installation.site_packages:
                if _key(folder) not in known:
                    site.addsitedir(folder)
    finally:
        added = [path for path in sys.path if path not in before]
        if added:
            sys.path[:] = [path for path in sys.path if path not in added] + added

        _added.extend(added)
        importlib.invalidate_caches()


@_check_types.do
def sync(enabled: bool, extra_locations: list[str]) -> list[Installation]:
    """
    Make ``sys.path`` match the settings.

    The search is done the first time, and again only when the extra locations
    changed or :func:`forget` was called. Turning it off removes the folders;
    a library a script already imported stays imported until the application
    is restarted.

    :param enabled: Whether installed libraries are to be usable.
    :type enabled: bool

    :param extra_locations: Folders the user named.
    :type extra_locations: list[str]

    :returns: The installations in use, empty when turned off.
    :rtype: list[Installation]
    """

    global _searched

    with _lock:
        if not enabled:
            _remove_paths()
            _installations.clear()
            _searched = None
            return []

        wanted = tuple(extra_locations)
        if _searched != wanted:
            found = find_installations(extra_locations)
            _remove_paths()
            _add_paths(found)
            _installations[:] = found
            _searched = wanted

        return list(_installations)


@_check_types.do
def forget() -> None:
    """
    Have the next :func:`sync` search again.
    """

    global _searched

    with _lock:
        _searched = None
