# (c) 2025-2026 Kevin G. Schlosser

"""Work that several point moves of one change each ask for, done once, at the end of the change.

Moving a housing moves many points one after the other, and every one of them tells its wire, which would rebuild itself
each time. ``with one_pass():`` around the change, and the rebuild asks first::

    if _step_batch.later(self._recalculate_geometry):
        return

``later`` keeps one call per method per object; they run when the outermost ``one_pass`` ends, those asked for with
``last=True`` after the others (for work that reads what the others rebuild). Outside ``one_pass``, and off the main
thread, ``later`` says no and the caller does its work at once.
"""

import contextlib
import threading
from collections.abc import Callable, Iterator

from . import check_types as _check_types
from . import logger as _logger


# (calls, calls that go after them), each a dict used as an ordered set; None outside one_pass(). Main thread only.
_pending: tuple[dict, dict] | None = None


@contextlib.contextmanager
def one_pass() -> Iterator[None]:
    """Main thread: hold the calls :func:`later` is given until the outermost ``one_pass`` ends, then make each once."""
    global _pending

    if _pending is not None:
        yield
        return

    _pending = ({}, {})

    try:
        yield
    finally:
        # also after an error in the change: what did move has to be rebuilt
        try:
            _run(*_pending)
        finally:
            _pending = None


@_check_types.do
def _run(first: dict, last: dict) -> None:
    # a call may ask for more calls, so both are emptied until nothing is left
    while first or last:
        calls = first or last
        func = next(iter(calls))
        del calls[func]

        try:
            func()
        except Exception as err:  # NOQA
            _logger.traceback(err, 'a call held back for the end of a change failed')


@_check_types.do
def later(func: Callable[[], object], last: bool = False) -> bool:
    """Ask for *func* to be called when the change ends.

    :returns: ``False`` if no change is being collected: the caller is to do the work now.
    """
    if _pending is None or threading.current_thread() is not threading.main_thread():
        return False

    _pending[1 if last else 0][func] = None
    return True
