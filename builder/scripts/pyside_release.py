# © 2025-2026 Kevin G. Schlosser
#
# Where PySide6 for free-threaded Python (3.14t) comes from. PyPI has no cp314t
# wheel, so shiboken6 and PySide6 are installed from the releases of
# https://github.com/HarnessDesigner/pyside-setup. Used by dep_installer.py
# (Windows/macOS) and bootstrap.py (Linux) on the user's machine, and run
# directly by the CI workflows to put PySide6 into the build interpreter.

"""
Locate and install PySide6 for free-threaded Python (3.14t).

PyPI has no ``cp314t`` wheel, so ``shiboken6`` and ``PySide6`` come from the
releases of https://github.com/HarnessDesigner/pyside-setup. Used by
``dep_installer`` (Windows and macOS) and ``bootstrap`` (Linux) on the user's
machine, and run directly by the CI workflows to put PySide6 into the build
interpreter.
"""

import json
import platform
import ssl
import subprocess
import sys
import sysconfig
import urllib.request


PACKAGE_NAME = 'PySide6'

# Lists every wheel of the newest release with its platform, URL and SHA-256.
MANIFEST_URL = ('https://github.com/HarnessDesigner/pyside-setup/'
                'releases/latest/download/manifest.json')

# pip has to be given both in ONE call: pyside6 requires the matching shiboken6,
# which is on no package index.
_PROJECTS = ('shiboken6', 'pyside6')

_TIMEOUT_SECONDS = 60


def _ssl_context() -> ssl.SSLContext:
    """
    Build a TLS context with the system certificates and pip's CA file.

    A frozen Linux build cannot count on the build machine's certificate paths
    existing on the user's machine.

    :returns: The context.
    :rtype: ssl.SSLContext
    """

    from pip._vendor import certifi

    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return context


def _read_manifest() -> dict:
    """
    Download ``manifest.json`` of the newest release.

    :returns: The decoded manifest, with its ``tag`` and list of ``wheels``.
    :rtype: dict
    """

    with urllib.request.urlopen(
            MANIFEST_URL, context=_ssl_context(), timeout=_TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode('utf-8'))


def matches_this_platform(wheel_platform: str) -> bool:
    """
    Tell whether a wheel platform tag fits the running platform.

    On macOS only the prefix and architecture are checked, because the tag also
    carries the minimum OS version, which pip checks itself.

    :param wheel_platform: Platform tag of a wheel.
    :type wheel_platform: str

    :returns: ``True`` if the wheel can be installed here.
    :rtype: bool
    """

    if sys.platform == 'darwin':
        # The macOS tag carries the minimum OS version, which pip checks itself.
        return (wheel_platform.startswith('macosx')
                and wheel_platform.endswith((platform.machine(), 'universal2')))

    return wheel_platform == sysconfig.get_platform().replace('-', '_')


def wheel_requirements() -> list[str]:
    """
    Return the pip arguments that install PySide6 on this platform.

    Each is a wheel URL with its SHA-256 as the fragment, which pip verifies.
    Both must go to pip in one call: ``pyside6`` requires the matching
    ``shiboken6``, which is on no package index.

    :returns: The ``shiboken6`` and ``pyside6`` requirement strings.
    :rtype: list[str]

    :raises RuntimeError: The release has no wheel for this platform.
    """

    manifest = _read_manifest()
    found = {}

    for wheel in manifest['wheels']:
        if matches_this_platform(wheel['platform']):
            found[wheel['project']] = f'{wheel["url"]}#sha256={wheel["sha256"]}'

    missing = [name for name in _PROJECTS if name not in found]

    if missing:
        raise RuntimeError(
            f'PySide6 release {manifest["tag"]} has no {", ".join(missing)} '
            f'wheel for {sysconfig.get_platform()}')

    return [found[name] for name in _PROJECTS]


def main() -> int:
    """
    Install PySide6 into the interpreter running this script.

    :returns: pip's exit status.
    :rtype: int

    :raises RuntimeError: The release has no wheel for this platform.
    """

    command = [sys.executable, '-m', 'pip', 'install'] + wheel_requirements()
    return subprocess.run(command, check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
