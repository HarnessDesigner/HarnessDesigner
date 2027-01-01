# © 2025-2026 Kevin G. Schlosser

"""
PyInstaller builds of the application and of the dependency installer.

:func:`build_installer` freezes the installed ``harness_designer`` package
into a onedir bundle (``.app`` on macOS) and prunes it;
:func:`build_dependency_installer` builds the separate one-file
``dep_installer`` used on Windows and macOS to install PySide6. Both run from
``builder/scripts``, where PyInstaller writes its ``build`` and ``dist``
folders.
"""

import sys
import os
import gc
import shutil

import platform
import warnings

from . import collect_stdlib
from . import collect_modules
from . import prune_dist

if sys.platform.startswith('darwin'):
    import plistlib


def build_dependency_installer():
    """
    Build ``dep_installer``, the GUI that installs the external packages.

    Windows and macOS only. Linux uses no separate installer process: the main
    app's ``bootstrap.py`` shows the same PySide6 license screen itself on first
    launch (see ``builder/scripts/license_screen.py``, shared by both), so on
    Linux this prints a message and returns.

    The Qt license texts are bundled into the one-file payload so the license
    screen works before any of the application's own files exist.
    """

    if sys.platform.startswith('linux'):
        print('build_dependency_installer: skipped on Linux (not used there).')
        return

    base_path = os.path.abspath(os.path.dirname(__file__))

    # ico = os.path.join(
    #     base_path, '..', 'installer_scripts', 'windows', 'assets',
    #     'harness_designer.ico',
    # )

    licenses_dir = os.path.join(base_path, '..', 'harness_designer', 'licenses')

    args = [
        f'--add-binary={sys.executable}{os.pathsep}.',
        '--collect-all=pip',
        # distlib.resources.finder() resolves finders by loader type; PyInstaller's
        # FrozenImporter is not registered, causing DistlibException at pip import
        # time.  This hook patches finder() before installer.py runs.
        '--runtime-hook=rthook_pip_distlib.py',
        '--name=dep_installer',
        '--onefile',
        '--noconfirm',
        '--clean',
    ]

    # Bundled directly into the --onefile payload (at its root, read back via
    # sys._MEIPASS -- see dep_installer.py's _licenses_dir()) so the new
    # license Accept/Cancel screen (--phase pre) is self-contained and never
    # depends on the main app's own files existing yet.
    for fname in ('LGPLv3.txt', 'GPLv3.txt', 'Qt-Commercial-Reference.txt'):
        args.append(f'--add-data={os.path.join(licenses_dir, fname)}{os.pathsep}.')

    args.append('dep_installer.py')

    # --windowed forces PyInstaller to build a macOS .app bundle, which
    # can't coexist with --onefile (a bundle is a directory, not a single
    # file) — PyInstaller deprecated the combination. dep_installer is only
    # ever launched as a subprocess (see build_pkg.sh / postinstall), never
    # double-clicked from Finder, so the console-suppression --windowed
    # gives on Windows isn't needed here on macOS; the Tkinter window still
    # displays normally without it.
    if sys.platform == 'win32':
        args.append('--windowed')

    cwd = os.getcwd()
    os.chdir(os.path.join(base_path, 'scripts'))

    gc.collect()

    import PyInstaller.__main__

    PyInstaller.__main__.run(args)

    os.chdir(cwd)


def _clean_dist(app_dir):
    """
    Remove files that are not needed at runtime from a frozen application.

    Reduces the size of the PyInstaller onedir (or ``.app`` bundle) before the
    installer is built. It removes:

    * Runtime-only packages: the ``pyside6``, ``shiboken6`` and ``apple_smi``
                             folders and ``bin`` launcher scripts. They are
                             installed on the target machine, and a leftover copy
                             would make pip skip the real install.
    * Source files: ``.py``, ``.pyi``, ``.pyx``, ``.c``, ``.cpp``, ``.h`` and
                    ``py.typed``; the bytecode is already in PyInstaller's
                    archive.
    * Foreign binaries: on Windows the PyOpenGL ``vc9`` / ``vc10`` DLLs, which
                        need old runtimes; elsewhere every ``.exe``, ``.dll`` and
                        ``.bat``.
    * ``__pycache__``: every such folder.
    * Empty folders: except ``*.dist-info`` folders and paths that
                     :func:`builder.prune_dist.is_protected_path` protects.

    The Tcl/Tk data folders are deliberately kept because PyInstaller's tkinter
    runtime hook fails at startup without them. A count of what was removed is
    printed.

    :param app_dir: Root folder of the frozen application.
    :type app_dir: str
    """

    # .py — redundant: PyInstaller already compiled everything it analyzed into
    # its internal archive as bytecode; the .py copies left on disk are from
    # --collect-all data collection and are never imported by the frozen app.
    _REMOVE_EXTS = frozenset(['.py', '.pyi', '.pyx', '.c', '.cpp', '.h'])

    # _tcl_data / _tk_data must be kept — PyInstaller's pyi_rth__tkinter runtime
    # hook checks for _tcl_data at startup and crashes with FileNotFoundError
    # if it is absent, even when the app itself does not call tkinter directly.
    _REMOVE_DATADIRS = frozenset()

    # PyOpenGL ships freeglut/gle DLLs for vc9 (VS2008) and vc10 (VS2010) that
    # require MSVCR90.dll / MSVCR100.dll — old runtimes absent on modern Windows.
    # The vc15 (VS2017+) variants use the universal CRT and are sufficient.
    #
    # On non-Windows targets, several cross-platform wheels bundle Windows-only
    # binaries as data regardless of platform — pip's vendored distlib ships
    # its w32/w64/w64-arm/t32/t64/t64-arm.exe launcher stubs unconditionally,
    # PyOpenGL bundles its freeglut/gle .dll accelerators the same way, and
    # ctypes.macholib carries a .bat helper — none of which the Linux/macOS
    # build has any runtime use for. Beyond being dead weight, shipping real
    # Windows PE binaries inside a Linux/macOS archive is also exactly the
    # "foreign executable embedded in an unrelated-platform archive" shape
    # that browser/AV download scanners flag as suspicious, so strip every
    # .exe/.dll/.bat unconditionally on those targets.
    if sys.platform.startswith('win'):
        _remove_dll_suffixes = ('.vc9.dll', '.vc10.dll')
        _foreign_platform_exts = frozenset()
    else:
        _remove_dll_suffixes = ()
        _foreign_platform_exts = frozenset(['.exe', '.dll', '.bat'])

    # File names (lower-cased) treated as license files worth keeping
    # _LICENSE_NAMES = frozenset([
    #     'license', 'license.txt', 'license.md', 'license.rst',
    #     'licence', 'licence.txt',
    #     'copying', 'copying.txt', 'copying.rst',
    #     'notice', 'notice.txt',
    #     'license.apache', 'license.bsd', 'license.external', 'license.lgpl',
    #     'authors', 'authors.txt', 'authors.rst',
    # ])

    n_files = 0
    n_dirs = 0

    # PySide6 / shiboken6 / GPU vendor SMI bindings are
    # installed at runtime by dep_installer.py, never bundled with the app
    # (see the matching --exclude-module list in build_installer()). If any
    # of them end up in the onedir output anyway — e.g. a developer
    # pip-installs PySide6 straight into this dist folder to test-run HD.exe
    # standalone without going through the full installer — leaving them
    # here means {app} ships with a "pyside6-x.y.z.dist-info" already in
    # place. pip install --target then sees the requirement as already
    # satisfied and silently skips the real install, shipping whatever
    # partial copy happened to be sitting here at packaging time. Strip them
    # unconditionally so dep_installer.py is always the sole source of these
    # packages.
    _RUNTIME_ONLY_PREFIXES = (
        'pyside6', 'shiboken6', 'apple_smi',
    )

    for name in os.listdir(app_dir):
        lname = name.lower()
        if lname.endswith('.dist-info'):
            stem = lname.split('-', 1)[0]
        else:
            stem = lname

        has_prefix = any(stem == f'{pfx}_essentials' or stem == f'{pfx}_addons'
                         for pfx in _RUNTIME_ONLY_PREFIXES)

        if stem in _RUNTIME_ONLY_PREFIXES or has_prefix:
            path = os.path.join(app_dir, name)
            shutil.rmtree(path, ignore_errors=True)
            n_dirs += 1

    bin_dir = os.path.join(app_dir, 'bin')
    if os.path.isdir(bin_dir):
        for fname in os.listdir(bin_dir):
            if fname.lower().startswith(('pyside6-', 'shiboken6-')):
                try:
                    os.remove(os.path.join(bin_dir, fname))
                    n_files += 1
                except OSError:
                    pass

    # licenses_dir = os.path.join(app_dir, 'licenses')
    # os.makedirs(licenses_dir, exist_ok=True)

    for root, dirs, files in os.walk(app_dir, topdown=False):
        # Remove unwanted individual files
        for fname in files:
            flower = fname.lower()

            has_suffix = any(flower.endswith(s) for s in _remove_dll_suffixes)
            ext = os.path.splitext(fname)[1]
            if (ext in _REMOVE_EXTS or has_suffix or flower == 'py.typed'
                    or ext in _foreign_platform_exts):
                try:
                    os.remove(os.path.join(root, fname))
                    n_files += 1
                except OSError:
                    pass

        # Remove unwanted directories (walking bottom-up so children go first)
        for dname in dirs:
            dir_path = os.path.join(root, dname)
            if dname in _REMOVE_DATADIRS or dname == '__pycache__':
                try:
                    shutil.rmtree(dir_path, ignore_errors=True)
                    n_dirs += 1
                except OSError:
                    pass
                continue

            if dname.endswith('.dist-info'):
                continue

            if prune_dist.is_protected_path(dir_path):
                continue

            # topdown=False means dname was already fully visited (its own
            # files removed, its own now-empty subdirs pruned) in an
            # earlier iteration of this same walk, so an empty listdir()
            # here is final, not a snapshot that a later step could still
            # fill in.
            try:
                if not os.listdir(dir_path):
                    os.rmdir(dir_path)
                    n_dirs += 1
            except OSError:
                pass

    print(f'_clean_dist: removed {n_files} files and {n_dirs} directories')


def build_installer():
    """
    Freeze the application with PyInstaller and prune the result.

    The options are assembled from the stdlib and third-party module lists of
    :mod:`builder.collect_stdlib` and :mod:`builder.collect_modules` plus the
    platform specific settings. The executable is built as ``HD`` and its folder
    is renamed to ``harness_designer`` afterwards. :func:`_clean_dist` and
    :func:`builder.prune_dist.prune_dist` then trim the output, and on macOS the
    custom ``Info.plist`` keys are merged into the generated one.

    The working directory is changed to ``builder/scripts`` for the build and
    restored afterwards.
    """

    # Setuptools/pkg_resources emit EasyInstallDeprecationWarning and
    # SetuptoolsDeprecationWarning whenever those modules are imported.
    # PyInstaller's analysis phase imports them to trace dependencies, so
    # these warnings flood the build log.  Filter them before PyInstaller runs.
    # In-process filter (covers the analysis phase which runs in this process):
    warnings.filterwarnings('ignore', category=DeprecationWarning, module='setuptools')
    warnings.filterwarnings('ignore', category=DeprecationWarning, module='pkg_resources')

    # Subprocess filter (covers any workers PyInstaller forks for collection):
    _pw = os.environ.get('PYTHONWARNINGS', '')
    _suppress = 'ignore::DeprecationWarning:setuptools,ignore::DeprecationWarning:pkg_resources'
    os.environ['PYTHONWARNINGS'] = f'{_pw},{_suppress}' if _pw else _suppress

    base_path = os.path.abspath(os.path.dirname(__file__))

    std_lib = collect_stdlib.get_modules()
    modules = collect_modules.get_modules()
    test_excludes = collect_modules.get_test_excludes()

    script = 'run.py'

    args = []
    args += std_lib
    args += modules
    args += test_excludes

    # Bundle python.exe so the bootstrap can use it as sys.executable for pip
    # subprocess calls — without this, pip spawns the frozen exe as Python.
    args.extend([f'--add-binary={sys.executable}{os.pathsep}.'])

    # pip must be importable from inside the frozen bootstrap.
    args.extend(['--collect-all=pip'])

    # Same fix as build_dependency_installer(): distlib.resources.finder()
    # resolves finders by loader type, and PyInstaller's FrozenImporter
    # isn't registered, causing DistlibException at pip import time.
    # bootstrap.py's install() runs pip from inside THIS build too (the
    # comment above -- "pip must be importable from inside the frozen
    # bootstrap" -- already says so), so it needs the same runtime hook;
    # omitting it here was the actual bug behind a user-reported crash
    # ("Unable to locate finder for 'pip._vendor.distlib'") when bootstrap's
    # self-heal path actually ran pip inside the main app, 2026-10-19.
    args.extend(['--runtime-hook=rthook_pip_distlib.py'])

    # PySide6 and macOS's GPU/SoC monitoring binding are installed
    # at runtime by the dependency installer, not bundled with the app.
    # Exclude them even if they are importable in the build environment so
    # they do not end up in the PyInstaller bundle.
    #
    # PySide6 for 3.14t is our own build (see scripts/pyside_release.py): the
    # PySide6 package plus the shiboken6 binding layer.
    # Excluding the top-level names covers all submodules (QtCore, QtWidgets,
    # etc.) because PyInstaller excludes children when a parent is excluded.
    #
    # apple_smi is a GPU/SoC vendor binding that probes for a display
    # driver's shared library at import time. CI build machines don't have
    # GPU drivers installed, so PyInstaller's binary dependency walk can't
    # resolve (and therefore can't bundle) whatever driver DLL the compiled
    # extension links against — the module would look bundled but be
    # broken at runtime even on an end-user machine that does have the
    # driver. Installed at runtime instead, on the actual target machine,
    # exactly like PySide6. Windows/Linux GPU monitoring (nvapi, pyamd_adl)
    # doesn't have this problem -- they're ctypes wrappers that only dlopen
    # the driver on first actual use, not at import time -- so they're
    # ordinary bundled pyproject.toml dependencies, not excluded here
    # (replaced nvidia-ml-py/amdsmi, which used to be in this exclude list
    # and were runtime-installed the same way apple_smi still is -- see
    # harness_designer/gpu/nvidia/backend.py, harness_designer/gpu/amd/backend.py).
    for mod in (
        'PySide6',
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtWidgets',
        'PySide6.QtOpenGL',
        'PySide6.QtOpenGLWidgets',
        'PySide6.QtNetwork',
        'shiboken6',
        'apple_smi',
        # optional extras whose dependencies are not installed
        'pyparsing.diagram',                    # needs railroad
        'scipy._lib.array_api_compat.torch',    # needs torch
        # scipy 1.17.1 removed _cdflib but its PyInstaller hook still declares it
        'scipy.special._cdflib',
        # OpenGL Tk/Togl integration — not available in headless environments
        'OpenGL.Tk',
        # GLES3 is a mobile/embedded-only API — unavailable on all desktop platforms
        'OpenGL.raw.GLES3',
        # distutils sub-modules that no longer exist but are referenced by
        # pip's metadata, causing spurious ERROR log lines. Only list names that
        # setuptools/_distutils does NOT have: PyInstaller aliases each module
        # there to distutils.*, and raises ValueError when that name is already
        # excluded (distutils._macos_compat stopped the build that way).
        'distutils._collections',
        'distutils.command.bdist_msi',
        'distutils.command.bdist_wininst',
        'distutils.command.py37compat',
        'distutils.py35compat',
        'distutils.py38compat',
        # pycparser generates these at runtime; they are not bundled
        'pycparser.lextab',
        'pycparser.yacctab',
        # ipykernel is the Jupyter kernel — not needed at runtime
        'ipykernel',
        'matplotlib_inline',    # IPython/Jupyter display hook
        # wxPython is never imported by harness_designer itself (the app is
        # pure PySide6/Qt) -- it's only importable here because it happens to
        # be installed in the build environment for an unrelated reason.
        # --collect-all=IPython reaches IPython.terminal.pt_inputhooks.wx /
        # IPython.lib.guisupport (plain `import wx`, one of several optional
        # GUI event-loop integrations IPython ships); since the import
        # actually succeeds in this build env, PyInstaller bundles the whole
        # wx package (core/msw/html/adv/siplib binaries) instead of treating
        # it as the optional dependency it is -- found 2026-10-19 when the
        # installer turned out ~100+ MB heavier than expected.
        'wx',
        # PyMuPDF (`fitz`) -- harness_designer only ever uses ezdxf's PyQt
        # drawing backend (ezdxf.addons.drawing.pyqt.PyQtBackend, see
        # ui/widgets/cad_datasheet_ctrl.py), never the pymupdf one, but
        # ezdxf.addons.drawing.pymupdf's `import fitz` gets swept in the same
        # way wx did above (also importable here, also never actually used;
        # this used to arrive transitively through wx.lib.pdfviewer.viewer's
        # own `import fitz` too, before wx was excluded -- found 2026-10-19).
        'fitz',
        'pymupdf',
        # Cython compiler itself — already ran at build time, not needed at runtime
        'Cython',
        'prompt_toolkit.contrib.ssh',           # needs asyncssh which is not installed
        # collect_stdlib.py already skips requesting --collect-all for these, but
        # that only stops us from asking -- it doesn't stop PyInstaller's own
        # analysis from bundling them anyway if some other module imports them.
        # A hard exclude is needed to actually keep them out. This bit in
        # particular: Lib/test/tokenizedata/bad_coding.py is a deliberately
        # malformed fixture (bad "uft-8" encoding declaration) that CPython's own
        # test_tokenize.py uses to verify error handling -- PyInstaller's static
        # analysis tries to tokenize it while scanning for imports and crashes
        # with an uncaught SyntaxError/LookupError instead of skipping over it.
        # NOTE: unittest is NOT excluded here (unlike test/idlelib/lib2to3) --
        # it's a real, legitimately-imported-at-runtime stdlib package (e.g.
        # pyparsing.testing does `import unittest` for its assertion-helper
        # mixins, reached transitively via ezdxf); excluding it caused a real
        # `ModuleNotFoundError: No module named 'unittest'` at runtime.
        'test',
        'idlelib',
        'lib2to3',
    ):
        args.extend([f'--exclude-module={mod}'])

    info_plist = None
    if sys.platform.startswith('win'):
        args.extend(['--icon=../../harness_designer/image/icon_256x256.png'])
        args.extend(['--name=HD'])
        # the version shown in HD.exe's file properties
        version_file = os.path.join(base_path, 'version_info.txt')
        args.extend([f'--version-file={version_file}'])
        for mod in ('_curses', 'curses'):
            args.extend([f'--exclude-module={mod}'])

    elif sys.platform.startswith('darwin'):
        arch = platform.machine()   # x86_64 or arm64
        args.extend([f'--target-arch={arch}'])
        args.extend(['--icon=../../harness_designer/image/icon_256x256.png'])
        args.extend(['--name=HD'])
        args.extend(['--osx-bundle-identifier=com.kevinschlosser.harnessdesigner'])
        _candidate = os.path.join(
            os.path.dirname(base_path), 'installer_scripts', 'macos', 'Info.plist')

        if os.path.exists(_candidate):
            info_plist = _candidate

        # OpenGL_accelerate is unreliable on Apple Silicon.
        if arch == 'arm64':
            args.extend(['--exclude-module=OpenGL_accelerate'])
    else:
        # Linux: no platform-specific icon flag; name binary HD so it doesn't
        # collide with the harness_designer/ Python package directory.
        args.extend(['--name=HD', '--exclude-module=OpenGL.osmesa'])

    args.extend([
        '--collect-all=harness_designer',
        # These three packages use lazy/dynamic imports that PyInstaller's
        # static analysis cannot fully trace:
        #   IPython      — __getattr__-based lazy loading in __init__.py; 100+
        #                  submodules only resolved at attribute access time.
        #   prompt_toolkit — registry-based lazy imports; submodules like
        #                  auto_suggest/filters/keys are never explicitly imported.
        #   pygments     — entry-points / plugin-registry for lexers, formatters,
        #                  and styles; none are explicit imports in the package.
        '--collect-all=IPython',
        '--collect-all=prompt_toolkit',
        '--collect-all=pygments',
        # With --name=HD the executable is always HD or HD.exe — no longer
        # collides with the harness_designer/ package dir on any platform.
        '--contents-directory=.',
        # Strip assert statements from archived bytecode (level 1 keeps
        # docstrings; level 2 also removes them which can break packages
        # that use __doc__ at runtime).
        '--optimize=1',
        # Runs the frozen interpreter with -X gil=0: a free-threaded Python turns the
        # GIL back on for the whole process as soon as one extension that has not
        # declared itself safe is imported, and a plugin's own dependencies would
        # otherwise be able to do that. multiprocessing workers are this same exe, so
        # they get it too. On a standard (GIL) interpreter the option is ignored.
        '--python-option=X gil=0',
        '--noconfirm',
        '--clean',
        '--windowed',
        f'{script}',
    ])

    cwd = os.getcwd()

    scripts_dir = os.path.join(base_path, 'scripts')
    os.chdir(scripts_dir)

    # --noconfirm overwrites files but os.symlink() raises FileExistsError if a
    # symlink already exists.  Clean both the PyInstaller outputs (HD.app / HD)
    # and the post-renamed paths (harness_designer.app / harness_designer) so
    # neither leaves stale symlinks for the next build.
    for candidate in ('harness_designer.app', 'harness_designer', 'HD.app', 'HD'):
        old_dist = os.path.join(scripts_dir, 'dist', candidate)
        if os.path.exists(old_dist):
            shutil.rmtree(old_dist)

    gc.collect()

    # PyInstaller 6.x on macOS can add the Python framework symlink to COLLECT's
    # TOC twice, causing os.symlink() to fail with FileExistsError on the second
    # attempt.  Additionally, PyInstaller sometimes copies the Python binary as a
    # regular file first and then tries to create a symlink at the same path,
    # also causing FileExistsError.  Use lexists (catches both regular files and
    # symlinks, including broken ones) and unlink before recreating.
    _orig_symlink = os.symlink
    if sys.platform.startswith('darwin'):

        def _dedup_symlink(src, dst, *_a, **_kw):
            """
            Stand-in for :func:`os.symlink` that replaces an existing destination.

            Installed on macOS only while PyInstaller runs, which can try to create the
            same link twice, or a link where it already copied a regular file.

            :param src: Target of the link.
            :type src: str

            :param dst: Path of the link; anything already there is unlinked first.
            :type dst: str

            :param _a: Further positional arguments, passed to the real function.

            :param _kw: Further keyword arguments, passed to the real function.
            """

            if os.path.lexists(dst):
                os.unlink(dst)

            _orig_symlink(src, dst, *_a, **_kw)

        os.symlink = _dedup_symlink

    import PyInstaller.__main__

    try:
        PyInstaller.__main__.run(args)
    finally:
        os.symlink = _orig_symlink

    # Rename HD.app / HD / HD/ → harness_designer.app / harness_designer so that
    # installer scripts find the expected paths without modification.  The binary
    # inside the onedir is always named HD (or HD.exe on Windows).
    if sys.platform.startswith('darwin'):
        _old = os.path.join(scripts_dir, 'dist', 'HD.app')
        _new = os.path.join(scripts_dir, 'dist', 'harness_designer.app')
    else:
        _old = os.path.join(scripts_dir, 'dist', 'HD')
        _new = os.path.join(scripts_dir, 'dist', 'harness_designer')
    if os.path.exists(_old):
        shutil.move(_old, _new)

    # Strip type stubs, C sources, dist-info, __pycache__, and empty dirs from
    # the PyInstaller output before the installer packages everything up.
    if sys.platform.startswith('darwin'):
        _dist_dir = os.path.join(scripts_dir, 'dist', 'harness_designer.app')
    else:
        _dist_dir = os.path.join(scripts_dir, 'dist', 'harness_designer')

    _clean_dist(_dist_dir)

    # Second pass: strip dependency payload that's dead specifically for
    # this app (whole bundled test suites, Fortran/Cython/link-time build
    # artifacts, and a few packages' features harness_designer never
    # calls into) -- see prune_dist.py for the audit behind each removal.
    prune_dist.prune_dist(_dist_dir)

    # --info-plist is not a valid PyInstaller CLI flag; merge custom keys into
    # the generated Info.plist after the build instead.
    if info_plist:
        app_plist = os.path.join(
            scripts_dir, 'dist', 'harness_designer.app', 'Contents', 'Info.plist')

        if os.path.exists(app_plist):
            with open(app_plist, 'rb') as _f:
                _app_data = plistlib.load(_f)

            with open(info_plist, 'rb') as _f:
                _custom = plistlib.load(_f)

            _app_data.update(_custom)

            with open(app_plist, 'wb') as _f:
                plistlib.dump(_app_data, _f)

    os.chdir(cwd)
