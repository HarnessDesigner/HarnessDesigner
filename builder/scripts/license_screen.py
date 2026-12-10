# © 2025-2026 Kevin G. Schlosser
#
# Shared PySide6/Qt third-party license Accept/Cancel screen -- used by both
# dep_installer.py (Windows/macOS, run during package installation) and
# bootstrap.py (Linux, run from inside the main app on first launch, since
# Linux has no separate installer process any more).

"""
The PySide6/Qt license Accept/Cancel screen.

Shared by ``dep_installer`` (Windows and macOS, during installation) and
``bootstrap`` (Linux, on first launch from inside the application, since
Linux has no separate installer process), so that it reads the same
everywhere.
"""

import os
import sys
import tkinter as tk


_LICENSE_FILENAMES = ('LGPLv3.txt', 'GPLv3.txt', 'Qt-Commercial-Reference.txt')


def resolve_licenses_dir(bundled_subdir=''):
    """
    Locate the bundled copy of ``harness_designer/licenses``.

    Unfrozen, the folder in the source tree is returned.

    :param bundled_subdir: Path of the licenses folder under ``sys._MEIPASS``
                           when frozen: ``''`` for ``dep_installer``, which adds
                           the ``.txt`` files at the root, or
                           ``'harness_designer/licenses'`` for the main
                           application, built with ``--collect-all``.
    :type bundled_subdir: str

    :returns: Path of the folder.
    :rtype: str
    """

    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        return os.path.join(meipass, bundled_subdir) if bundled_subdir else meipass
    # Unfrozen/dev fallback: this file lives at builder/scripts/license_screen.py
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), 'harness_designer', 'licenses')


def _read_license_file(licenses_dir, filename):
    """
    Read one license text file.

    :param licenses_dir: Folder holding the license files.
    :type licenses_dir: str

    :param filename: File to read.
    :type filename: str

    :returns: The text, or a "not found" note if the file cannot be read.
    :rtype: str
    """

    try:
        with open(os.path.join(licenses_dir, filename), 'r', encoding='utf-8') as f:
            return f.read()
    except OSError:
        return f'[{filename} not found]'


def license_text(licenses_dir):
    """
    Build the full license text shown on the screen.

    A notice about the PySide6 and Shiboken6 build is followed by the LGPLv3, the
    GPLv3 and the commercial license referral. It mirrors
    ``_qt_license_text()`` of the application's About dialog and is kept separate
    because this module must not import the ``harness_designer`` package.

    :param licenses_dir: Folder holding the license files.
    :type licenses_dir: str

    :returns: The combined text.
    :rtype: str
    """

    sep = '\n\n' + ('=' * 78) + '\n\n'
    notice = (
        'This application uses PySide6 and Shiboken6 (Qt for Python) with the\n'
        'Qt framework. These are a modified, unofficial build for free-threaded\n'
        'Python, maintained by HarnessDesigner; it is not provided, endorsed or\n'
        'supported by The Qt Company or the Qt Project. It is used here under\n'
        'the GNU Lesser General Public License, Version 3 (LGPLv3), dynamically\n'
        'linked as a separate, independently replaceable component -- it is not\n'
        'compiled into this application\'s own code. The Qt libraries are the\n'
        'unmodified official binaries. Some parts of the package, among them the\n'
        'Qt tools and some Qt modules, are under the GPLv3; the NOTICE.txt\n'
        'shipped with the package names them.\n\n'
        'Copyright (C) The Qt Company Ltd. and contributors.\n\n'
        'Source code, including the modifications:\n'
        '    https://github.com/HarnessDesigner/pyside-setup\n'
        'Qt source code:\n'
        '    https://download.qt.io/official_releases/qt/\n\n'
        'The full text of the LGPLv3 and the GPLv3 (which the LGPLv3 '
        'incorporates by\nreference) follows, along with the commercial-license '
        'referral notice\nshipped in PySide6\'s own package metadata.\n'
    )
    return (
        notice
        + sep + _read_license_file(licenses_dir, 'LGPLv3.txt')
        + sep + _read_license_file(licenses_dir, 'GPLv3.txt')
        + sep + 'PySide6\'s own bundled notice:\n\n'
        + _read_license_file(licenses_dir, 'Qt-Commercial-Reference.txt')
    )


def build_license_screen(root, licenses_dir, on_accept, on_cancel):
    """
    Build the license Accept/Cancel screen as a frame inside a Tk window.

    :param root: Window the frame is packed into.
    :type root: tkinter.Tk

    :param licenses_dir: Folder holding the license files.
    :type licenses_dir: str

    :param on_accept: Called with no arguments when Accept is pressed.
    :type on_accept: Callable[[], None]

    :param on_cancel: Called with no arguments when Cancel is pressed.
    :type on_cancel: Callable[[], None]

    :returns: The frame.
    :rtype: tkinter.Frame
    """

    frame = tk.Frame(root, padx=16, pady=12)
    frame.pack(fill='both', expand=True)

    tk.Label(
        frame,
        text='This application depends on PySide6/Qt, licensed separately under\n'
             'the terms below. Please review before continuing.',
        font=('Segoe UI', 10), justify='left', anchor='w',
    ).pack(fill='x', pady=(0, 8))

    text_frame = tk.Frame(frame)
    text_frame.pack(fill='both', expand=True)

    scrollbar = tk.Scrollbar(text_frame)
    scrollbar.pack(side='right', fill='y')

    text_widget = tk.Text(
        text_frame, wrap='word', yscrollcommand=scrollbar.set, font=('Consolas', 8),
    )
    text_widget.insert('1.0', license_text(licenses_dir))
    text_widget.config(state='disabled')
    text_widget.pack(side='left', fill='both', expand=True)
    scrollbar.config(command=text_widget.yview)

    button_frame = tk.Frame(frame, pady=10)
    button_frame.pack(fill='x')

    tk.Button(button_frame, text='Cancel', width=12, command=on_cancel).pack(
        side='right', padx=(6, 0))
    tk.Button(button_frame, text='Accept', width=12, command=on_accept).pack(
        side='right')

    return frame
