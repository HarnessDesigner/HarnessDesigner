# © 2025-2026 Kevin G. Schlosser

"""
Top-level package state and entry point for :mod:`harness_designer`.
"""

from typing import TYPE_CHECKING, Union as _Union

import multiprocessing
import sys

import OpenGL

from . import check_types as _check_types

# we are going to set up the logging before anything else gets done.
from . import logger as _logger
from . import config as _config

# PyOpenGL reads this once, when the first of its modules is imported, so it is set here, before anything in the
# package can have imported ``OpenGL.GL``
OpenGL.ERROR_CHECKING = _config.Config.debug.opengl.error_checking


if TYPE_CHECKING:
    from . import splash_screen as _splash_screen
    from . import ui as _ui


splash: _Union["_splash_screen.Splash", None] = None
_mainframe: _Union["_ui.MainFrame", None] = None
_app = None


@_check_types.do
def __main__(args=None):
    """
    Start the application and run its main event loop.

    A frozen build calls :func:`multiprocessing.freeze_support` first. The
    :class:`~harness_designer.app.App` object is kept in the module global
    ``_app``.

    :param args: Command line arguments without the program name;
                 ``None`` uses ``sys.argv[1:]``.
    :type args: list[str] | None
    """

    from . import app

    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        multiprocessing.freeze_support()

    if args is None:
        args = sys.argv[1:]

    global _app

    _app = app.App(args)
    _app.MainLoop()
