# © 2025-2026 Kevin G. Schlosser

"""
Install missing runtime dependencies from inside the frozen application.

The Windows and macOS installers install PySide6 ahead of time with
``dep_installer``. This module covers the application being run without
them, which is always the case on Linux: :func:`run` shows the PySide6
license and installs it with the bundled copy of pip.
"""

import sys
import os
import importlib

import pyside_release


def _lib_dir():
    """
    Return the folder dependencies are installed into.

    :returns: The folder of the running executable.
    :rtype: str
    """

    return os.path.dirname(sys.executable)


def _python_exe():
    """
    Return a real Python interpreter for pip to use.

    pip starts subprocesses with :data:`sys.executable` while installing wheels,
    which in a frozen app is the app itself. ``build.py`` therefore bundles
    ``python.exe``, which PyInstaller extracts to ``sys._MEIPASS``.

    :returns: The bundled ``python.exe`` if present, else ``sys.executable``.
    :rtype: str
    """

    # PyInstaller extracts bundled binaries to sys._MEIPASS at runtime.
    # python.exe is added to the bundle explicitly in build.py so that
    # pip's internal subprocess calls (used during wheel installs) use a
    # real interpreter rather than the frozen bootstrap exe.
    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        candidate = os.path.join(meipass, 'python.exe')
        if os.path.exists(candidate):
            return candidate
    return sys.executable


def _is_importable(name):
    """
    Tell whether a module can be imported, importing it in the process.

    :param name: Module name.
    :type name: str

    :returns: ``False`` if the import raises :class:`ImportError`.
    :rtype: bool
    """

    try:
        importlib.import_module(name)
        return True
    except ImportError:
        return False


def _fix_permissions(path):
    """
    Make an installed folder inherit its parent's permissions again.

    Defensive step after ``pip install --target`` on Windows, where installed
    folders have come out unreadable. Runs ``icacls /reset`` over the tree and
    does nothing on other platforms; a failure is ignored.

    :param path: Folder to reset.
    :type path: str
    """

    if sys.platform != 'win32':
        return

    import subprocess

    try:
        subprocess.run(
            ['icacls', path, '/reset', '/T', '/C', '/Q'],
            capture_output=True, check=False,
        )
    except OSError:
        pass


def _run_pyside6_install_ui():
    """
    Show the PySide6 license and, if accepted, install PySide6.

    The Accept/Cancel screen (:mod:`license_screen`, shared with
    ``dep_installer``) and the progress bar use the same Tk window, not two
    dialogs. The window ignores its close button and pip runs in a background
    thread.

    :returns: ``True`` once PySide6 is installed, ``False`` if the user cancelled
              (nothing is installed then) or the install did not succeed.
    :rtype: bool
    """

    import threading
    import tkinter as tk
    from tkinter import ttk

    import license_screen

    root = tk.Tk()
    root.title('PySide6 Installation')
    root.geometry('520x440')
    root.resizable(False, False)
    root.protocol('WM_DELETE_WINDOW', lambda: None)

    accepted = {'value': None}

    def _on_accept():
        """
        Record that the license was accepted and leave the Tk main loop.
        """

        accepted['value'] = True
        root.quit()

    def _on_cancel():
        """
        Record that the license was declined and leave the Tk main loop.
        """

        accepted['value'] = False
        root.quit()

    license_screen.build_license_screen(
        root,
        license_screen.resolve_licenses_dir('harness_designer/licenses'),
        _on_accept,
        _on_cancel,
    )
    root.mainloop()

    if not accepted['value']:
        root.destroy()
        return False

    # Same window, same root -- swap the license frame for a progress
    # screen and run the actual pip install in a background thread so the
    # window stays responsive.
    for child in root.winfo_children():
        child.destroy()

    root.geometry('440x160')

    frame = tk.Frame(root, padx=20, pady=16)
    frame.pack(fill='both', expand=True)
    tk.Label(
        frame, text='Installing PySide6, please wait…',
        font=('Segoe UI', 10), pady=8,
    ).pack()
    bar = ttk.Progressbar(frame, length=380, mode='indeterminate')
    bar.pack(pady=6)
    bar.start(12)

    result = {'ok': None}

    def worker():
        """
        Install PySide6 in the background, then stop the Tk main loop.

        The loop is stopped even if the install raises (no network, no wheel for this
        platform), because the window cannot be closed by the user.
        """

        # The window ignores its close button, so it has to be quit even when
        # the install raises (no network, no wheel for this platform).
        try:
            result['ok'] = install(pyside_release.PACKAGE_NAME)
        finally:
            root.after(0, root.quit)

    threading.Thread(target=worker, daemon=True).start()
    root.mainloop()
    root.destroy()

    return bool(result['ok'])


def install(package, import_name=None):
    """
    Install a package beside the executable unless it can already be imported.

    pip is run in this process with ``--target`` set to the folder of the
    executable. PySide6 is installed from the release wheels that
    :func:`pyside_release.wheel_requirements` lists.

    :param package: Name passed to pip.
    :type package: str

    :param import_name: Module name to test, if different from ``package``.
    :type import_name: str | None

    :returns: ``True`` if it was already importable or pip succeeded.
    :rtype: bool

    :raises RuntimeError: There is no PySide6 wheel for this platform.
    """

    lib = _lib_dir()

    if lib not in sys.path:
        sys.path.insert(0, lib)

    if _is_importable(import_name or package):
        return True

    os.makedirs(lib, exist_ok=True)

    if package == pyside_release.PACKAGE_NAME:
        requirements = pyside_release.wheel_requirements()
    else:
        requirements = [package]

    original_executable = sys.executable
    sys.executable = _python_exe()
    try:
        from pip._internal.cli.main import main as pip_main
        exit_code = pip_main([
            'install',
            '--target', lib,
            '--quiet',
        ] + requirements)
    finally:
        sys.executable = original_executable

    _fix_permissions(os.path.join(lib, (import_name or package).split('.')[0]))

    importlib.invalidate_caches()
    return exit_code == 0


def run():
    """
    Make sure PySide6 is installed before the application imports it.

    The process exits if the user declines the license or the install fails.
    Exit status is 0 in both cases.
    """

    lib = _lib_dir()
    if lib not in sys.path:
        sys.path.insert(0, lib)

    # Mirror the PACKAGES list in installer.py.
    # The Inno Setup/macOS installers normally handle this ahead of time;
    # this catches the case where the app is run without going through
    # them -- always true on Linux, which has no separate install-time step
    # for this any more (see installer_scripts/linux/install.sh and
    # builder/installer.py's build_deb()).
    if _is_importable('PySide6'):
        return

    if not _run_pyside6_install_ui():
        sys.exit(0)
