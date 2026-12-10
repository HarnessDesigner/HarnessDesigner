# © 2025-2026 Kevin G. Schlosser
#
# Where OCP (the Python bindings for OCCT) for free-threaded Python (3.14t)
# comes from: our own build, released at https://github.com/kdschlosser/OCP.
# Run directly by the CI workflows to put OCP into the build interpreter, whose
# copy is then bundled into the frozen app.

"""
Install OCP for free-threaded Python (3.14t) from our own release.

OCP is the Python binding for OCCT. It is released at
https://github.com/kdschlosser/OCP and run from here by the CI workflows to
put it into the build interpreter, whose copy is then bundled into the frozen
application.
"""

import json
import os
import subprocess
import sys
import sysconfig
import urllib.request

import pyside_release


# The release to install. Change it together with the OCP== pin in
# pyproject.toml and requirements.txt.
RELEASE_TAG = '8.0.0.0t'

# The release has no manifest file, so GitHub's API is what lists its wheels and
# their SHA-256 digests.
RELEASE_URL = f'https://api.github.com/repos/kdschlosser/OCP/releases/tags/{RELEASE_TAG}'

_TIMEOUT_SECONDS = 60


def _read_release() -> dict:
    """
    Fetch the release description from GitHub's API.

    The ``GITHUB_TOKEN`` environment variable is sent when set. GitHub limits
    anonymous requests per address, and hosted CI runners share addresses.

    :returns: The decoded JSON of the release.
    :rtype: dict
    """

    request = urllib.request.Request(
        RELEASE_URL, headers={'Accept': 'application/vnd.github+json'})

    # GitHub limits anonymous API requests per address, and hosted runners share
    # addresses, so the workflows pass their token.
    token = os.environ.get('GITHUB_TOKEN')

    if token:
        request.add_header('Authorization', f'Bearer {token}')

    with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode('utf-8'))


def wheel_requirement() -> str:
    """
    Return the pip argument that installs OCP on this platform.

    It is the wheel's URL with its SHA-256 as the fragment, which pip verifies.

    :returns: The requirement string.
    :rtype: str

    :raises RuntimeError: The release has no wheel for this platform.
    """

    for asset in _read_release()['assets']:
        name = asset['name']

        if not name.endswith('.whl'):
            continue

        # the platform tag is the last part of a wheel's file name
        platform_tag = name[:-len('.whl')].rsplit('-', 1)[1]

        if pyside_release.matches_this_platform(platform_tag):
            # GitHub writes the digest as "sha256:<hex>", pip wants "sha256=<hex>"
            digest = asset['digest'].replace(':', '=', 1)
            return f'{asset["browser_download_url"]}#{digest}'

    raise RuntimeError(
        f'OCP release {RELEASE_TAG} has no wheel for {sysconfig.get_platform()}')


def main() -> int:
    """
    Install OCP into the interpreter running this script.

    :returns: pip's exit status.
    :rtype: int

    :raises RuntimeError: The release has no wheel for this platform.
    """

    command = [sys.executable, '-m', 'pip', 'install', wheel_requirement()]
    return subprocess.run(command, check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
