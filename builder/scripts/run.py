# © 2025-2026 Kevin G. Schlosser

"""
Entry script of the frozen application.

PyInstaller freezes this file as the program's start. It installs an
excepthook that prints unhandled exceptions, selects the ``spawn``
multiprocessing method, lets ``bootstrap`` install PySide6 if it is missing
and only then imports ``harness_designer``.
"""

import os
import sys
import traceback


_original_excepthook = sys.excepthook


def _excepthook(exc_type, exc_value, exc_tb):
    """
    Print an unhandled exception to stdout, then call the original excepthook.

    :param exc_type: Class of the exception.
    :type exc_type: type[BaseException]

    :param exc_value: The exception instance.
    :type exc_value: BaseException

    :param exc_tb: Traceback of the exception.
    :type exc_tb: types.TracebackType | None
    """

    print("UNHANDLED EXCEPTION:")

    traceback.print_exception(exc_type, exc_value, exc_tb)

    _original_excepthook(exc_type, exc_value, exc_tb)


sys.excepthook = _excepthook


if __name__ == '__main__':
    import multiprocessing

    multiprocessing.set_start_method('spawn')

sys.path.insert(0, os.path.dirname(__file__))

import bootstrap  # NOQA
bootstrap.run()

import harness_designer  # NOQA


def main():
    """
    Start the application by calling ``harness_designer.__main__``.
    """

    harness_designer.__main__()


if __name__ == '__main__':
    main()

