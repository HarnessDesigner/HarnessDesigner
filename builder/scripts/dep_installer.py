# © 2025-2026 Kevin G. Schlosser

"""
Tkinter program that installs PySide6 for the Windows and macOS installers.

Built as a one-file executable by :mod:`builder.build`. It is run twice with
a ``--phase`` argument:

* ``pre``: before any file is copied. Checks that the application is not
           running and offers to back up and remove an existing install.
* ``install``: after the files are copied. Shows the PySide6 license and, in
               the same window, installs the packages with pip.

It must not import the ``harness_designer`` package. The exit status is 0 on
success, 1 on an error and 3 if the user cancelled.
"""

import argparse
import datetime
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import license_screen
import pyside_release

WINDOW_TITLE = 'PySide6 Installation'

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_CANCELLED = 3   # distinct from argparse's own usage-error exit code (2)


# Required packages — always installed.
# Format: ('pip install name', 'import name', 'friendly label')
#
# apple_smi is excluded from the PyInstaller bundle (see builder/build.py)
# because CI build machines have no GPU driver installed for PyInstaller to
# resolve against, and is installed here instead — on the actual target
# machine — same as PySide6. Version matches the platform marker in
# pyproject.toml. nvapi/pyamd_adl (see harness_designer/gpu/nvidia/backend.py,
# harness_designer/gpu/amd/backend.py) don't have this problem -- they're
# ctypes wrappers that only dlopen the driver on first actual use, not at
# import time -- so they're ordinary bundled pyproject.toml dependencies,
# not installed here.
if sys.platform == 'darwin':
    _GPU_PACKAGES = [
        ('apple_smi==0.1.4', 'apple_smi', 'Apple SMI (GPU/SoC monitoring)'),
    ]
else:
    _GPU_PACKAGES = []

# PySide6 is not on a package index for free-threaded Python: _install_all()
# swaps its name for the release wheels pyside_release.py points at.
REQUIRED_PACKAGES = [
    (pyside_release.PACKAGE_NAME, 'PySide6', 'PySide6 (Qt UI framework)'),
] + _GPU_PACKAGES


def _python_exe():
    """
    Return a real Python interpreter for pip to use.

    :returns: ``python.exe`` extracted from the bundle if present, else
              ``sys.executable``.
    :rtype: str
    """

    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        candidate = os.path.join(meipass, 'python.exe')
        if os.path.exists(candidate):
            return candidate
    return sys.executable


def _app_binary_path(app_dir):
    """
    Return the path of the application's executable inside its folder.

    :param app_dir: Installation folder, or the ``.app`` bundle on macOS.
    :type app_dir: str

    :returns: Path of ``HD.exe`` or ``HD`` for this platform.
    :rtype: str
    """

    if sys.platform == 'win32':
        return os.path.join(app_dir, 'HD.exe')
    if sys.platform == 'darwin':
        bundled = os.path.join(app_dir, 'Contents', 'MacOS', 'HD')
        if os.path.exists(bundled):
            return bundled
        return os.path.join(app_dir, 'HD')
    return os.path.join(app_dir, 'HD')


def _is_app_running():
    """
    Check whether the application process is running, as well as possible.

    ``tasklist`` is used on Windows and ``pgrep`` elsewhere.

    :returns: ``False`` if it is not running or the tool cannot be run.
    :rtype: bool
    """

    try:
        if sys.platform == 'win32':
            out = subprocess.run(
                ['tasklist', '/FI', 'IMAGENAME eq HD.exe', '/NH'],
                capture_output=True, text=True, check=False,
            ).stdout
            return 'HD.exe' in out
        out = subprocess.run(
            ['pgrep', '-x', 'HD'], capture_output=True, text=True, check=False,
        )
        return out.returncode == 0
    except OSError:
        return False


def _appdata_dir():
    """
    Return the application's per-user data folder.

    Mirrors ``get_appdata()`` of ``harness_designer/utils/paths.py`` without
    importing the package, since this script stays standalone.

    :returns: Path of the folder; it may not exist.
    :rtype: str
    """

    home = os.path.expanduser('~')
    if sys.platform == 'win32':
        return os.path.join(home, 'AppData', 'Roaming', 'HarnessDesigner')
    return os.path.join(home, '.HarnessDesigner')


def _backup_user_data(dest_dir):
    """
    Zip the per-user data folder into another folder.

    The original is not touched.

    :param dest_dir: Folder the zip file is written to.
    :type dest_dir: str

    :returns: Path of the zip file, or ``None`` if there is no data folder.
    :rtype: str | None
    """

    import zipfile

    appdata = _appdata_dir()
    if not os.path.isdir(appdata):
        return None

    timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    zip_path = os.path.join(dest_dir, f'HarnessDesigner_backup_{timestamp}.zip')
    parent = os.path.dirname(appdata)

    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        for dirpath, _dirs, filenames in os.walk(appdata):
            for fname in filenames:
                fpath = os.path.join(dirpath, fname)
                zf.write(fpath, os.path.relpath(fpath, parent))

    return zip_path


def _remove_old_install(app_dir):
    """
    Remove a previous installation.

    On Windows the Inno Setup uninstaller is preferred, which keeps Add/Remove
    Programs and the Start Menu consistent. It is run with ``/NODATAPROMPT`` so
    that user data is never deleted, whatever was answered about a backup. It can
    return before it has finished deleting, so the folder is polled for up to 10
    seconds. Whatever is left (and everything on macOS, which has no uninstaller
    and keeps no user data in the ``.app``) is removed with
    :func:`shutil.rmtree`.

    :param app_dir: Installation folder to remove.
    :type app_dir: str

    :raises subprocess.CalledProcessError: The uninstaller failed.
    """

    uninstaller = os.path.join(app_dir, 'unins000.exe') if sys.platform == 'win32' else None

    if uninstaller and os.path.isfile(uninstaller):
        subprocess.run(
            [uninstaller, '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NODATAPROMPT'],
            check=True,
        )
        # Inno's uninstaller copies itself to a temp location and re-execs so
        # it can delete its own original file, so the subprocess above can
        # return before deletion is actually finished -- poll briefly rather
        # than assuming app_dir is already gone.
        deadline = time.time() + 10
        while os.path.isdir(app_dir) and time.time() < deadline:
            time.sleep(0.5)

    if os.path.isdir(app_dir):
        shutil.rmtree(app_dir, ignore_errors=True)


def _show_message_dialog(root, message, buttons):
    """
    Show a modal dialog with a message and named buttons.

    :param root: Owner window.
    :type root: tkinter.Tk

    :param message: Text of the dialog.
    :type message: str

    :param buttons: Button captions, laid out from right to left.
    :type buttons: list[str]

    :returns: Caption of the clicked button, or ``None`` if the window was
              closed.
    :rtype: str | None
    """

    result = {'choice': None}

    win = tk.Toplevel(root)
    win.title(WINDOW_TITLE)
    win.resizable(False, False)
    win.transient(root)

    tk.Label(win, text=message, padx=24, pady=18, wraplength=380, justify='left').pack()

    btn_frame = tk.Frame(win, pady=12)
    btn_frame.pack()

    def _choose(name):
        """
        Store the answer and close the dialog.

        :param name: Caption of the clicked button, or ``None`` on window close.
        :type name: str | None
        """

        result['choice'] = name
        win.destroy()

    for name in buttons:
        tk.Button(btn_frame, text=name, width=12,
                  command=lambda n=name: _choose(n)).pack(side='right', padx=6)

    win.protocol('WM_DELETE_WINDOW', lambda: _choose(None))
    win.update_idletasks()
    win.grab_set()
    root.wait_window(win)
    return result['choice']


def _run_phase_pre(root, app_dir):
    """
    Run the checks that must pass before files are copied.

    The user is asked to close a running application. If an installation exists,
    they are asked to confirm its removal and offered a backup of their data. The
    PySide6 license is deliberately not shown here; it belongs to the install
    phase, in the same window as the pip install.

    :param root: Hidden main window that owns the dialogs.
    :type root: tkinter.Tk

    :param app_dir: Installation folder.
    :type app_dir: str

    :returns: ``EXIT_OK``, ``EXIT_ERROR`` or ``EXIT_CANCELLED``.
    :rtype: int
    """

    while _is_app_running():
        choice = _show_message_dialog(
            root,
            'Harness Designer is currently running.\n'
            'Please close it before continuing.',
            ['Retry', 'Cancel'],
        )
        if choice != 'Retry':
            return EXIT_CANCELLED

    binary = _app_binary_path(app_dir)
    if os.path.exists(binary):
        choice = _show_message_dialog(
            root,
            'An existing installation of Harness Designer was found.\n'
            'It needs to be removed before continuing.',
            ['Continue', 'Cancel'],
        )
        if choice != 'Continue':
            return EXIT_CANCELLED

        backup_choice = _show_message_dialog(
            root,
            'Back up your database, parts library and projects first?\n\n'
            'This can be large -- make sure the destination you choose has\n'
            'enough free space.',
            ['Yes', 'No'],
        )
        if backup_choice == 'Yes':
            dest = filedialog.askdirectory(parent=root, title='Choose a backup destination')
            if dest:
                try:
                    _backup_user_data(dest)
                except Exception as exc:  # NOQA
                    messagebox.showerror(WINDOW_TITLE, f'Backup failed:\n{exc}', parent=root)

        try:
            _remove_old_install(app_dir)
        except (OSError, subprocess.CalledProcessError) as exc:
            messagebox.showerror(
                WINDOW_TITLE, f'Could not remove the existing installation:\n{exc}', parent=root)
            return EXIT_ERROR

    return EXIT_OK


def _install_all(target_dir, packages, on_status, on_progress):
    """
    Install each package into a folder with pip.

    ``--upgrade`` and ``--force-reinstall`` are given because otherwise a
    leftover of an earlier partial install makes pip skip the package and still
    exit 0, so a broken install looks like success. PySide6 is replaced by its
    release wheels. :data:`sys.executable` is swapped for a real interpreter
    while pip runs.

    :param target_dir: Folder passed to ``--target``.
    :type target_dir: str

    :param packages: ``(pip_name, import_name, label)`` tuples.
    :type packages: list[tuple[str, str, str]]

    :param on_status: Called with a status message.
    :type on_status: Callable[[str], None]

    :param on_progress: Called with the fraction done, from 0.0 to 1.0.
    :type on_progress: Callable[[float], None]

    :raises RuntimeError: pip failed, or there is no PySide6 wheel for this
                          platform.
    """

    original_executable = sys.executable
    sys.executable = _python_exe()
    try:
        from pip._internal.cli.main import main as pip_main

        total = len(packages)
        for i, (package, _, label, *_rest) in enumerate(packages):
            on_status(f'({i + 1}/{total})  {label}')
            on_progress(i / total)

            if package == pyside_release.PACKAGE_NAME:
                requirements = pyside_release.wheel_requirements()
            else:
                requirements = [package]

            exit_code = pip_main([
                'install',
                '--target', target_dir,
                '--quiet',
                # Without these, pip sees a leftover dist-info/RECORD from any
                # earlier partial or manually-cleaned install in target_dir and
                # silently no-ops ("Target directory ... already exists.
                # Specify --upgrade to force replacement.") while still
                # exiting 0 — so a broken PySide6 install looks like success.
                '--upgrade',
                '--force-reinstall',
            ] + requirements)
            if exit_code != 0:
                raise RuntimeError(f'pip failed for {package!r} (exit {exit_code})')

        on_status('All components installed successfully.')
        on_progress(1.0)
    finally:
        sys.executable = original_executable


def _build_progress_screen(root, target_dir, packages):
    """
    Show the progress bar and start installing in a background thread.

    The window is destroyed shortly after the thread finishes.

    :param root: Window the screen is built in.
    :type root: tkinter.Tk

    :param target_dir: Folder to install into.
    :type target_dir: str

    :param packages: ``(pip_name, import_name, label)`` tuples.
    :type packages: list[tuple[str, str, str]]

    :returns: The started thread, and a dict whose ``'error'`` entry receives any
              exception raised while installing.
    :rtype: tuple[threading.Thread, dict]
    """

    frame = tk.Frame(root, padx=20, pady=16)
    frame.pack(fill='both', expand=True)

    tk.Label(
        frame,
        text='Installing components, please wait…',
        font=('Segoe UI', 10),
        pady=8,
    ).pack()

    bar = ttk.Progressbar(frame, length=380, mode='determinate', maximum=100)
    bar.pack(pady=6)

    lbl_status = tk.Label(frame, text='', pady=4, fg='#444')
    lbl_status.pack()

    result = {'error': None}

    def on_status(msg):
        """
        Show a status message, handed to the Tk thread with ``after``.

        :param msg: Message to show.
        :type msg: str
        """

        root.after(0, lbl_status.config, {'text': msg})

    def on_progress(fraction):
        """
        Move the progress bar, handed to the Tk thread with ``after``.

        :param fraction: Fraction done, from 0.0 to 1.0.
        :type fraction: float
        """

        root.after(0, bar.config, {'value': fraction * 100})
        root.after(0, root.update_idletasks)

    def worker():
        """
        Run :func:`_install_all`, keep any exception and close the window.
        """

        try:
            _install_all(target_dir, packages, on_status, on_progress)
        except Exception as exc:
            result['error'] = exc
        finally:
            root.after(600, root.destroy)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return thread, result


def main():
    """
    Parse the command line and run the requested phase.

    The ``pre`` phase exits with the code of :func:`_run_phase_pre`. The
    ``install`` phase exits with ``EXIT_CANCELLED`` if the license is declined.

    :raises Exception: Whatever error the install thread ran into is raised again
                       here.
    """

    parser = argparse.ArgumentParser(
        description='Harness Designer dependency installer.')
    parser.add_argument(
        '--phase', choices=['pre', 'install'], default='install',
        help='"pre": running/already-installed checks only (runs before '
             'any new files are copied). '
             '"install" (default): PySide6 license Accept/Cancel, then '
             '(same window) pip-install the required packages.',
    )
    parser.add_argument('target', help='app_dir (--phase pre) or target_lib_dir (--phase install)')
    args = parser.parse_args()

    root = tk.Tk()
    root.title(WINDOW_TITLE)
    root.resizable(False, False)
    root.protocol('WM_DELETE_WINDOW', lambda: None)

    if args.phase == 'pre':
        root.geometry('520x440')
        root.withdraw()
        code = _run_phase_pre(root, args.target)
        try:
            root.destroy()
        except tk.TclError:
            pass
        sys.exit(code)

    target_dir = args.target
    packages = REQUIRED_PACKAGES

    # PySide6 license Accept/Cancel, then (same window) the install progress
    # -- one continuous dialog, not two separate ones.
    root.geometry('520x440')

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
        root, license_screen.resolve_licenses_dir(), _on_accept, _on_cancel)
    root.mainloop()

    if not accepted['value']:
        root.destroy()
        sys.exit(EXIT_CANCELLED)

    for child in root.winfo_children():
        child.destroy()

    os.makedirs(target_dir, exist_ok=True)
    root.geometry('440x160')

    thread, result = _build_progress_screen(root, target_dir, packages)

    root.mainloop()
    thread.join()

    if result.get('error') is not None:
        raise result['error']


if __name__ == '__main__':
    main()
