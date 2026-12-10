# © 2025-2026 Kevin G. Schlosser

"""
In-place Cython compile of the whole application package for local testing.

Run directly (``python build.py``) from the repo root. It deletes every
``.c`` and ``.pyd`` file under ``harness_designer``, sets up the MSVC
environment on Windows, then hands every ``.py`` file (``__init__`` files and
anything ending in ``bak`` excluded) to ``Cythonize`` with ``--build``, so the
binaries are placed beside their sources. Importing the module does nothing.
"""

import os
import sys


if __name__ == '__main__':
    def iter_remove(p):
        """
        Delete every generated ``.c`` and ``.pyd`` file below a directory.

        Each removed path is printed.

        :param p: Directory to walk recursively.
        :type p: str
        """

        for file in os.listdir(p):
            file = os.path.join(p, file)

            if os.path.isdir(file):
                iter_remove(file)
            elif file.endswith('.c') or file.endswith('.pyd'):
                os.remove(file)
                print(file)


    iter_remove('harness_designer')

    if sys.platform.startswith('win'):
        import pyMSVC

        environment = pyMSVC.setup_environment()
        print(environment)

    from Cython.Build import Cythonize

    def iter_file(p):
        """
        Collect the Python source files below a directory that should be compiled.

        Entries whose name ends in ``bak`` are skipped, as is any ``.py`` file with
        ``__init__`` anywhere in its path.

        :param p: Directory to walk recursively.
        :type p: str

        :returns: Paths of the ``.py`` files, each prefixed with ``p``.
        :rtype: list[str]
        """

        res = []
        for file in os.listdir(p):

            if file.endswith('bak'):
                continue

            file = os.path.join(p, file)

            if os.path.isdir(file):
                res.extend(iter_file(file))
            elif file.endswith('.py') and '__init__' not in file:
                res.append(file)

        return res

    files = iter_file('harness_designer')
    for item in files:
        print(item)
    print()


    Cythonize.main(['-3', '--build', '--parallel=16'] + files)

