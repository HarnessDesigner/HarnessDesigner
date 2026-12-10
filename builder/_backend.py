# © 2025-2026 Kevin G. Schlosser
#
# PEP 517 build backend for harness_designer — no setuptools anywhere. See
# builder/wheel_build.py for the actual wheel/sdist assembly and
# builder/compiler.py for the per-platform compile/link recipes.
#
# Toggle: pip install . --config-settings cythonize=false builds a fast,
# uncompiled dev wheel (plain .py for the auto-discovered modules; bvh/culling
# always compile — they have no plain-Python fallback).

"""
PEP 517 build backend for harness_designer, without setuptools.

``pyproject.toml`` points ``build-backend`` here. The work is done by
:mod:`builder.wheel_build`; the per-platform compile and link recipes are in
:mod:`builder.compiler`.

``pip install . --config-settings cythonize=false`` builds a fast, uncompiled
development wheel: plain ``.py`` for the auto-discovered modules. The
hand-written ``.pyx`` extensions are always compiled because they have no
plain Python fallback.
"""

from . import wheel_build


def get_requires_for_build_wheel(config_settings=None):
    """
    PEP 517 hook listing extra requirements for building a wheel.

    :param config_settings: Settings from the build frontend; not used.
    :type config_settings: dict | None

    :returns: An empty list, everything needed is in ``[build-system] requires``.
    :rtype: list
    """

    return []


def get_requires_for_build_sdist(config_settings=None):
    """
    PEP 517 hook listing extra requirements for building an sdist.

    :param config_settings: Settings from the build frontend; not used.
    :type config_settings: dict | None

    :returns: An empty list, everything needed is in ``[build-system] requires``.
    :rtype: list
    """

    return []


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    """
    PEP 517 hook that builds the wheel.

    :param wheel_directory: Directory the finished wheel is written to.
    :type wheel_directory: str

    :param config_settings: Settings from the build frontend, such as
                            ``cythonize=false``.
    :type config_settings: dict | None

    :param metadata_directory: Part of the PEP 517 signature; not used.
    :type metadata_directory: str | None

    :returns: Whatever :func:`builder.wheel_build.build_wheel` returns, the file
              name of the wheel.
    :rtype: str
    """

    return wheel_build.build_wheel(wheel_directory, config_settings)


def build_sdist(sdist_directory, config_settings=None):
    """
    PEP 517 hook that builds the source distribution.

    :param sdist_directory: Directory the finished sdist is written to.
    :type sdist_directory: str

    :param config_settings: Settings from the build frontend.
    :type config_settings: dict | None

    :returns: Whatever :func:`builder.wheel_build.build_sdist` returns, the file
              name of the sdist.
    :rtype: str
    """

    return wheel_build.build_sdist(sdist_directory, config_settings)
