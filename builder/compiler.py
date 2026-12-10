# © 2025-2026 Kevin G. Schlosser
#
# Per-platform compile/link for the .c files Cython generates. Every file
# gets the exact same arguments — there's no per-module customization here,
# since the two hand-written extensions (bvh/culling) don't need anything
# the auto-discovered modules don't also get for free (numpy's include dir
# and API macro are harmless on files that don't touch numpy's C API).
#
# POSIX flags are derived from sysconfig, which already encodes the correct
# platform-specific recipe (e.g. -fPIC on Linux; -arch arm64 -arch x86_64
# -fno-common -dynamic for a universal2 build on macOS) — confirmed against
# real captured compile/link lines from this project's own CI runs. Windows
# has no sysconfig equivalent, so its flags are the stable, hardcoded recipe
# distutils._msvccompiler has used since Python 3.5, also confirmed against
# a captured CI log. MSVC/Windows-SDK include and lib search paths are not
# re-specified here — cl.exe/link.exe auto-search the INCLUDE/LIB
# environment variables, which builder.msvc_env.activate() already sets.

"""
Per-platform compile and link of the C files Cython generates.

Every file gets the same arguments; the hand-written extensions need nothing
the auto-discovered modules do not also get (numpy's include directory and
API macro are harmless on files that do not use numpy's C API).

POSIX flags come from :mod:`sysconfig`, which already holds the platform
recipe (``-fPIC`` on Linux, the ``-arch`` flags of a universal2 build on
macOS). Windows has no equivalent, so its flags are the stable hardcoded
recipe distutils used. Both were checked against real compile and link lines
from this project's CI. The MSVC and Windows SDK search paths are not given
here: ``cl.exe`` and ``link.exe`` read ``INCLUDE`` and ``LIB``, which
:func:`builder.msvc_env.activate` sets.
"""

import concurrent.futures
import os
import sys
import sysconfig

from . import spawn

_DEFINES = [('NPY_NO_DEPRECATED_API', 'NPY_1_7_API_VERSION')]


def ext_suffix():
    """
    Return the file name suffix of an extension module on this interpreter.

    :returns: The ``EXT_SUFFIX`` config variable, for example
              ``.cp311-win_amd64.pyd``.
    :rtype: str
    """

    return sysconfig.get_config_var('EXT_SUFFIX')


def python_include_dir():
    """
    Return the folder that holds the CPython headers.

    :returns: Path of the include folder.
    :rtype: str
    """

    return sysconfig.get_paths()['include']


def _module_init_name(dotted_name):
    """
    Return the last component of a dotted module name.

    It is the name used in the exported ``PyInit_<name>`` symbol.

    :param dotted_name: Dotted module name.
    :type dotted_name: str

    :returns: The part after the last ``.``.
    :rtype: str
    """

    return dotted_name.rsplit('.', 1)[-1]


def _quote(arg):
    """
    Wrap a command line argument in double quotes if it contains a space.

    :param arg: Argument to quote.
    :type arg: str

    :returns: The argument, quoted if needed.
    :rtype: str
    """

    return f'"{arg}"' if ' ' in arg else arg


def _run(cmd_parts, expected_output):
    """
    Run a compiler command and verify that it produced its output file.

    Every subprocess goes through :func:`builder.spawn.spawn`, whose read loop is
    the one working way found to drain both pipes of a child on Windows without
    deadlocking, so its internals are off limits.

    Its return code cannot be trusted: it pipes the command into a bare shell,
    and a bare ``cmd.exe`` fed this way exits 0 whatever the command did. So a
    failure is also a missing output file, or stderr text that does not contain
    "warning" (case-insensitive). Looking for "warning" and not "error" is
    deliberate: Cython's C is full of identifiers containing "error", which GCC
    and Clang echo back as source context on plain warnings.

    The old output file is removed first so that a leftover from an earlier build
    cannot make a failure look like success.

    :param cmd_parts: Command and arguments; arguments with spaces get quoted.
    :type cmd_parts: list[str]

    :param expected_output: File the command must create.
    :type expected_output: str

    :returns: The captured stderr text, empty if there was none.
    :rtype: str

    :raises RuntimeError: The command failed, as described above.
    """

    # Remove any stale output from a previous run first — otherwise a
    # leftover file from an earlier successful build could make this run's
    # failure look like a success purely because the file already existed.
    if os.path.exists(expected_output):
        os.remove(expected_output)

    cmd = ' '.join(_quote(p) for p in cmd_parts)
    returncode, error_text = spawn.spawn(cmd)

    is_error = (
        returncode != 0
        or not os.path.exists(expected_output)
        or (error_text and 'warning' not in error_text.lower())
    )
    if is_error:
        raise RuntimeError(
            f'command failed ({returncode}), expected output missing: '
            f'{expected_output!r}\n{cmd}\n{error_text}'
        )

    return error_text


def _posix_compile_cmd(c_path, obj_path, include_dirs):
    """
    Build the command that compiles one C file on Linux or macOS.

    ``CCSHARED`` (``-fPIC`` on Linux) is added to ``CFLAGS`` as distutils does
    for shared objects; without it the Linux link fails. On Linux
    ``-Wno-maybe-uninitialized`` silences a gcc false positive in Cython's own
    ctuple conversion helpers.

    :param c_path: C source file.
    :type c_path: str

    :param obj_path: Object file to write.
    :type obj_path: str

    :param include_dirs: Header search folders.
    :type include_dirs: list[str]

    :returns: The command and its arguments.
    :rtype: list[str]
    """

    cmd = sysconfig.get_config_var('CC').split()
    cmd += sysconfig.get_config_var('CFLAGS').split()

    # distutils compiles files destined for a shared object with
    # CFLAGS + CCSHARED, not CFLAGS alone (see customize_compiler() /
    # compiler_so in distutils.sysconfig) — CCSHARED is -fPIC on Linux.
    # Omitting it links fine on macOS (PIC is the default there) but fails
    # on Linux with "recompile with -fPIC".
    ccshared = sysconfig.get_config_var('CCSHARED')
    if ccshared:
        cmd += ccshared.split()

    if sys.platform.startswith('linux'):
        # Cython's own generated ctuple to/from Python-tuple conversion
        # helpers (__pyx_convert__from_py___pyx_ctuple_...) box a stack
        # struct field-by-field and `return` it by value even on their
        # error path, before every field is set -- the caller always
        # discards that returned struct when an exception is pending, so
        # it's never actually read, but gcc's flow analysis can't see
        # that and flags it anyway. Confirmed by regenerating the .c
        # ourselves and reproducing the warning at exactly this helper.
        # gcc is alone in flagging it (clang/MSVC don't), so it's a
        # gcc-only, Cython-only false positive -- nothing in this
        # project's own source can silence it.
        cmd.append('-Wno-maybe-uninitialized')

    for macro, value in _DEFINES:
        cmd.append(f'-D{macro}={value}')

    for include_dir in include_dirs:
        cmd.append(f'-I{include_dir}')

    cmd += ['-c', c_path, '-o', obj_path]
    return cmd


def _posix_link_cmd(obj_path, out_path):
    """
    Build the command that links one object file into a shared object.

    :param obj_path: Object file to link.
    :type obj_path: str

    :param out_path: Extension module to write.
    :type out_path: str

    :returns: The command and its arguments.
    :rtype: list[str]
    """

    cmd = sysconfig.get_config_var('LDSHARED').split()
    cmd += [obj_path, '-o', out_path]
    return cmd


def _windows_compile_cmd(c_path, obj_path, include_dirs):
    """
    Build the ``cl.exe`` command that compiles one C file.

    On a free-threaded interpreter ``Py_GIL_DISABLED`` is defined here, since one
    ``pyconfig.h`` serves both Windows builds of CPython; it also selects the
    ``python3XXt.lib`` to link.

    :param c_path: C source file.
    :type c_path: str

    :param obj_path: Object file to write.
    :type obj_path: str

    :param include_dirs: Header search folders.
    :type include_dirs: list[str]

    :returns: The command and its arguments.
    :rtype: list[str]
    """

    cmd = ['cl.exe', '/c', '/nologo', '/O2', '/W3', '/GL', '/DNDEBUG', '/MD']

    # One pyconfig.h serves both Windows builds of CPython, so a free-threaded
    # one has to be named here. It also picks the python3XXt.lib to link.
    if sysconfig.get_config_var('Py_GIL_DISABLED'):
        cmd.append('/DPy_GIL_DISABLED=1')

    for macro, value in _DEFINES:
        cmd.append(f'/D{macro}={value}')

    for include_dir in include_dirs:
        cmd.append(f'-I{include_dir}')

    cmd += [f'/Tc{c_path}', f'/Fo{obj_path}']
    return cmd


def _windows_link_cmd(obj_path, out_path, dotted_name):
    """
    Build the ``link.exe`` command that makes a ``.pyd`` from an object file.

    ``/LTCG`` is required by the ``/GL`` compile flag and rules out incremental
    linking. The import library (and the ``.exp`` written beside it) is placed
    next to the object file so it never ends up in the staged wheel tree.

    :param obj_path: Object file to link.
    :type obj_path: str

    :param out_path: ``.pyd`` file to write.
    :type out_path: str

    :param dotted_name: Dotted module name, which gives the exported symbol.
    :type dotted_name: str

    :returns: The command and its arguments.
    :rtype: list[str]
    """

    libs_dir = os.path.join(sys.base_prefix, 'libs')
    init_name = _module_init_name(dotted_name)
    # /GL (compile step) requires /LTCG at link time, and /INCREMENTAL:NO
    # pairs with /LTCG (incremental linking is incompatible with it).
    # /IMPLIB is derived from obj_path, which the caller places in a scratch
    # obj_dir — not next to the final .pyd — so the .lib (and the .exp
    # link.exe writes alongside it automatically) never end up in the
    # staged wheel tree.
    implib_path = obj_path + '.lib'
    return [
        'link.exe', '/nologo', '/DLL', '/INCREMENTAL:NO', '/LTCG',
        f'/LIBPATH:{libs_dir}',
        f'/EXPORT:PyInit_{init_name}',
        obj_path,
        f'/OUT:{out_path}',
        f'/IMPLIB:{implib_path}',
    ]


def compile_one(dotted_name, c_path, output_path, obj_dir, include_dirs):
    """
    Compile and link one Cython generated C file into an extension module.

    Intermediate files are written to ``obj_dir``, kept apart from the folder of
    ``output_path``, which is the staging tree that gets zipped into the wheel.
    The object file is named after the unique dotted name, so ``obj_dir`` needs
    no sub-folders.

    :param dotted_name: Dotted module name.
    :type dotted_name: str

    :param c_path: C source file.
    :type c_path: str

    :param output_path: Extension module to write.
    :type output_path: str

    :param obj_dir: Scratch folder for intermediate files.
    :type obj_dir: str

    :param include_dirs: Header search folders.
    :type include_dirs: list[str]

    :returns: The warning text of both steps, empty if there was none.
    :rtype: str

    :raises RuntimeError: Compiling or linking failed.
    """

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    os.makedirs(obj_dir, exist_ok=True)

    obj_ext = '.obj' if sys.platform.startswith('win') else '.o'
    obj_path = os.path.join(obj_dir, dotted_name + obj_ext)

    if sys.platform.startswith('win'):
        compile_warning = _run(_windows_compile_cmd(c_path, obj_path, include_dirs), obj_path)
        link_warning = _run(_windows_link_cmd(obj_path, output_path, dotted_name), output_path)
    else:
        compile_warning = _run(_posix_compile_cmd(c_path, obj_path, include_dirs), obj_path)
        link_warning = _run(_posix_link_cmd(obj_path, output_path), output_path)

    return '\n'.join(w for w in (compile_warning, link_warning) if w)


def compile_all(jobs, max_workers=None):
    """
    Compile many modules in parallel and report the problems together.

    Every job runs to completion even if earlier ones failed or warned, so one
    bad file does not hide whatever else is wrong. Warnings are printed grouped
    by module after all jobs finish and do not fail the build.

    :param jobs: Tuples of ``(dotted_name, c_path, output_path, obj_dir,
                 include_dirs)``, the arguments of :func:`compile_one`.
    :type jobs: Iterable[tuple[str, str, str, str, list[str]]]

    :param max_workers: Number of threads; ``None`` means one per CPU.
    :type max_workers: int | None

    :raises RuntimeError: One or more modules failed to compile.
    """

    max_workers = max_workers or os.cpu_count()

    failures = []
    warnings = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_to_name = {
            pool.submit(compile_one, dotted_name, c_path, output_path, obj_dir, include_dirs): dotted_name
            for dotted_name, c_path, output_path, obj_dir, include_dirs in jobs
        }
        for future in concurrent.futures.as_completed(future_to_name):
            dotted_name = future_to_name[future]
            try:
                warning_text = future.result()
            except Exception as exc:
                failures.append(f'{dotted_name}:\n{exc}')
            else:
                if warning_text:
                    warnings.append(f'{dotted_name}:\n{warning_text}')

    if warnings:
        print(f'\n{len(warnings)} module(s) compiled with warnings:\n')
        print('\n\n'.join(warnings))
        print()

    if failures:
        raise RuntimeError(
            f'{len(failures)} of {len(future_to_name)} module(s) failed to compile:\n\n'
            + '\n\n'.join(failures)
        )
