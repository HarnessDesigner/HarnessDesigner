# © 2025-2026 Kevin G. Schlosser

"""
The identifier of the main thread, for the "am I on the main thread?" check.

Every place that needs to know whether it runs on the main thread compares the
calling thread's identifier with :data:`MAIN_THREAD_ID`::

    if threading.get_ident() == MAIN_THREAD_ID:
        ...

That is about twice as fast as ``threading.current_thread() is
threading.main_thread()`` (measured on 3.14t: 78 ns against 148 ns), because the
identifier is one integer and no ``Thread`` object has to be looked up. It is
also what the write queue already does. Do not go back to the object compare.

Import the name itself (``from .thread_ident import MAIN_THREAD_ID``, with the
right number of dots) and not the module, so the check costs no extra attribute
lookup. The module imports nothing from the package, so it can be imported from
anywhere without an import cycle.

The value is the identifier of the interpreter's main thread, which is the thread
that runs the Qt event loop, whichever thread imports this module first.
"""

import threading

MAIN_THREAD_ID = threading.main_thread().ident
