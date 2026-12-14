# © 2025-2026 Kevin G. Schlosser

"""Run a lookup on a thread so the dialog stays usable while the site answers."""

from typing import Any
from collections.abc import Callable

from PySide6 import QtCore

from ....plugins import scraper as _scraper
from .... import logger as _logger
from .... import check_types as _check_types


# a QThread must not be released while it runs, even if its dialog has closed
_running: set['Task'] = set()


class Task(QtCore.QThread):
    """
    Thread that runs one provider call.

    Signals:

    * done: ``(token, result)`` when the call succeeds.
    * failed: ``(token, message)`` when it raises.
    """

    #: (token, result)
    done = QtCore.Signal(object, object)
    #: (token, message)
    failed = QtCore.Signal(object, str)

    @_check_types.do
    def __init__(self, token: tuple, func: Callable, *args: tuple[Any]):
        """
        Prepare the call.  It does not start until :meth:`begin`.

        :param token: Emitted with the answer so it can be matched to the
                      request.
        :type token: tuple

        :param func: Function to run on the thread.
        :type func: collections.abc.Callable

        :param args: Arguments for ``func``.
        :type args: tuple[typing.Any]
        """

        super().__init__()

        self._token = token
        self._func = func
        self._args = args
        self.finished.connect(self._release)

    @_check_types.do
    def begin(self) -> None:
        """
        Start the thread and keep the object alive while it runs.
        """

        _running.add(self)
        self.start()

    @_check_types.do
    def run(self) -> None:
        """
        Call the function and emit :attr:`done` or :attr:`failed`.

        No exception leaves the thread.  Unexpected ones are logged.
        """

        try:
            result = self._func(*self._args)
        except _scraper.ScraperError as err:
            self.failed.emit(self._token, str(err))
        except Exception as err:  # NOQA -- nothing may escape the thread
            _logger.traceback(err, 'part lookup failed')
            self.failed.emit(self._token, 'The lookup failed. The log has the reason.')
        else:
            self.done.emit(self._token, result)

    @_check_types.do
    def _release(self) -> None:
        """
        Drop the reference that kept the finished thread alive.
        """

        _running.discard(self)
