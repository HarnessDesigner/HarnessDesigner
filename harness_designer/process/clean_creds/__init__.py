# © 2025-2026 Kevin G. Schlosser

"""
Platform-specific helpers for removing cached database credentials.

Only Windows is implemented. On other platforms :func:`run` does nothing.
"""

import sys


if sys.platform.startswith('win'):
    from . import win as module

    run = module.run

else:
    def run() -> None:
        """
        Do nothing; there is no credential cleanup on this platform.
        """

        pass
