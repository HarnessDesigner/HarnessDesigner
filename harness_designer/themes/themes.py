# © 2025-2026 Kevin G. Schlosser

"""
Finding and applying the Qt stylesheet themes of this package.
"""

import os

from .. import check_types as _check_types


BASE_PATH = os.path.dirname(__file__)


@_check_types.do
def get_themes() -> list[str]:
    """
    The names of the available themes.

    :returns: One name per subdirectory of the themes package.
    :rtype: list[str]
    """

    return [file for file in os.listdir(BASE_PATH)
            if os.path.isdir(os.path.join(BASE_PATH, file))]


@_check_types.do
def load_theme(theme_name: str) -> None:
    """
    Read a theme's stylesheet and apply it to the whole application.

    ``<theme_name>/<theme_name>.qss`` is read, the ``:/qss_icons/dark/rc``
    resource prefix baked into it is rewritten to the theme's own ``icons``
    directory on disk (with forward slashes, since Qt stylesheet URLs don't accept
    backslashes even on Windows), and the result is set on the application. Does
    nothing if the stylesheet file does not exist.

    :param theme_name: Name of the theme, as returned by :func:`get_themes`.
    :type theme_name: str
    """

    file_name = os.path.join(BASE_PATH, theme_name, theme_name + '.qss')
    if not os.path.exists(file_name):
        return

    with open(file_name, 'r') as f:
        theme = f.read()

    icon_path = os.path.join(BASE_PATH, theme_name, 'icons')
    icon_path = icon_path.replace('\\', '/')

    theme = theme.replace(':/qss_icons/dark/rc', icon_path)

    import harness_designer as hd

    hd._app.setStyleSheet(theme)  # NOQA
