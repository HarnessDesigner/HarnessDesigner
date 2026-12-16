# © 2025-2026 Kevin G. Schlosser
#
# Assembles the harness_designer wheel without setuptools: stage a build
# directory mirroring the final package layout, cythonize + compile the
# discovered modules into it, then hand the tree to wheel.wheelfile.WheelFile
# (which computes RECORD hashes and writes the archive for us).

"""
Assemble the harness_designer wheel and sdist without setuptools.

A build folder mirroring the final package layout is staged, the discovered
modules are cythonized and compiled into it, and the tree is handed to
:class:`wheel.wheelfile.WheelFile`, which computes the ``RECORD`` hashes and
writes the archive.
"""

import os
import shutil
import time

from . import compiler, cython_build, msvc_env

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
_PKG_NAME = 'harness_designer'
_IGNORE_DIRS = frozenset(['__pycache__'])


def _load_project_metadata():
    """
    Read the ``[project]`` table of ``pyproject.toml``.

    ``tomli`` is used where :mod:`tomllib` is not available.

    :returns: The table.
    :rtype: dict
    """

    try:
        import tomllib
    except ImportError:
        import tomli as tomllib

    with open(os.path.join(_REPO_ROOT, 'pyproject.toml'), 'rb') as f:
        data = tomllib.load(f)

    return data['project']


def _stage_assets(build_lib):
    """
    Copy the package files that are shipped as they are into the build folder.

    That is ``__init__.py``, ``__main__.py`` and every non-source asset. Modules
    that get compiled and hand-written ``.pyx`` files are skipped because
    :func:`_compile_modules` puts their output there instead; ``.pyi`` and ``.c``
    files are build time only and never shipped.

    :param build_lib: Staging folder of the wheel.
    :type build_lib: str
    """

    src_root = os.path.join(_REPO_ROOT, _PKG_NAME)

    for root, dirs, files in os.walk(src_root):
        dirs[:] = [d for d in dirs if d not in _IGNORE_DIRS]
        rel_dir = os.path.relpath(root, _REPO_ROOT)

        for name in files:
            stem, ext = os.path.splitext(name)
            is_module_source = ext == '.py' and stem not in ('__init__', '__main__')
            is_hand_written_ext = ext == '.pyx'
            if is_module_source or is_hand_written_ext or ext in ('.pyi', '.c'):
                continue

            src = os.path.join(root, name)
            dst = os.path.join(build_lib, rel_dir, name)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)


def _report_time(what, start):
    """
    Print how long a stage of the build took, to find the slow one on a CI runner.

    :param what: What the stage did.
    :type what: str

    :param start: :func:`time.perf_counter` value taken when the stage began.
    :type start: float
    """

    # flushed so it shows up where it happened in a piped log
    print(f'[build time] {what}: {time.perf_counter() - start:.1f} s '
          f'({os.cpu_count()} processors)', flush=True)


def _compile_modules(build_lib, cythonize_enabled):
    """
    Cythonize and compile the modules into the staging folder.

    With ``cythonize_enabled`` false (the fast development path) the discovered
    ``.py`` files are copied as they are and only the hand-written ``.pyx``
    extensions, which have no plain Python fallback, are compiled. The C and
    object files go under ``build`` in the repo root, and the working directory
    is changed to the repo root.

    :param build_lib: Staging folder of the wheel.
    :type build_lib: str

    :param cythonize_enabled: Compile the plain ``.py`` modules too.
    :type cythonize_enabled: bool

    :raises RuntimeError: Transpiling or compiling a module failed.
    """

    modules = cython_build.discover_modules(_PKG_NAME)

    if not cythonize_enabled:
        # Fast dev path: ship the auto-discovered .py files as-is. bvh/culling
        # have no plain-Python fallback, so they always compile regardless.
        plain_modules = [m for m in modules if not m[1].endswith('.pyx')]
        modules = [m for m in modules if m[1].endswith('.pyx')]

        for _, rel_path in plain_modules:
            dst = os.path.join(build_lib, rel_path)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(_REPO_ROOT, rel_path), dst)

    if not modules:
        return

    msvc_env.activate()

    os.chdir(_REPO_ROOT)
    build_dir = os.path.join(_REPO_ROOT, 'build', 'c')
    start = time.perf_counter()
    c_paths = cython_build.cythonize_to_c(modules, build_dir=build_dir)
    _report_time(f'transpiled {len(modules)} modules', start)

    obj_dir = os.path.join(_REPO_ROOT, 'build', 'obj')

    import numpy
    include_dirs = [compiler.python_include_dir(), numpy.get_include()]
    ext_suffix = compiler.ext_suffix()

    jobs = []
    for dotted_name, rel_source in modules:
        rel_no_ext = os.path.splitext(rel_source)[0]
        output_path = os.path.join(build_lib, rel_no_ext + ext_suffix)
        jobs.append((dotted_name, c_paths[dotted_name], output_path, obj_dir, include_dirs))

    start = time.perf_counter()
    compiler.compile_all(jobs)
    _report_time(f'compiled and linked {len(jobs)} modules', start)


def _wheel_tag():
    """
    Return the wheel compatibility tag of this interpreter and platform.

    :returns: ``<interpreter>-<abi>-<platform>`` of the most specific tag.
    :rtype: str
    """

    import packaging.tags

    tag = next(iter(packaging.tags.sys_tags()))
    return f'{tag.interpreter}-{tag.abi}-{tag.platform}'


def _write_metadata(dist_info_dir, project):
    """
    Write the ``METADATA`` file of the wheel.

    The readme named in ``pyproject.toml``, if it exists, becomes the body. The
    ``Requires-Dist`` lines are what :mod:`builder.collect_modules` later walks.

    :param dist_info_dir: ``.dist-info`` folder of the staged wheel.
    :type dist_info_dir: str

    :param project: The ``[project]`` table of ``pyproject.toml``.
    :type project: dict
    """

    lines = [
        'Metadata-Version: 2.1',
        f'Name: {project["name"]}',
        f'Version: {project["version"]}',
    ]
    if project.get('description'):
        lines.append(f'Summary: {project["description"]}')
    if project.get('readme'):
        lines.append('Description-Content-Type: text/markdown')
    if project.get('requires-python'):
        lines.append(f'Requires-Python: {project["requires-python"]}')
    for author in project.get('authors', []):
        if author.get('name'):
            lines.append(f'Author: {author["name"]}')
    for url_name, url in project.get('urls', {}).items():
        lines.append(f'Project-URL: {url_name}, {url}')
    for dep in project.get('dependencies', []):
        lines.append(f'Requires-Dist: {dep}')

    body = ''
    readme = project.get('readme')
    if readme:
        readme_path = os.path.join(_REPO_ROOT, readme)
        if os.path.exists(readme_path):
            with open(readme_path, encoding='utf-8') as f:
                body = f.read()

    content = '\n'.join(lines) + '\n\n' + body
    with open(os.path.join(dist_info_dir, 'METADATA'), 'w', encoding='utf-8') as f:
        f.write(content)


def _write_wheel_file(dist_info_dir, tag):
    """
    Write the ``WHEEL`` file of the wheel.

    :param dist_info_dir: ``.dist-info`` folder of the staged wheel.
    :type dist_info_dir: str

    :param tag: Compatibility tag from :func:`_wheel_tag`.
    :type tag: str
    """

    content = (
        'Wheel-Version: 1.0\n'
        'Generator: harness_designer_backend\n'
        'Root-Is-Purelib: false\n'
        f'Tag: {tag}\n'
    )
    with open(os.path.join(dist_info_dir, 'WHEEL'), 'w', encoding='utf-8') as f:
        f.write(content)


def build_wheel(wheel_directory, config_settings=None):
    """
    Build the wheel into a folder.

    The staging folder ``build/wheel`` is emptied first.

    :param wheel_directory: Folder the wheel is written to.
    :type wheel_directory: str

    :param config_settings: PEP 517 settings. ``cythonize=false`` skips compiling
                            the plain ``.py`` modules.
    :type config_settings: dict | None

    :returns: File name of the wheel.
    :rtype: str
    """

    config_settings = config_settings or {}
    cythonize_enabled = str(config_settings.get('cythonize', 'true')).lower() != 'false'

    project = _load_project_metadata()
    name = project['name']
    version = project['version']

    build_root = os.path.join(_REPO_ROOT, 'build', 'wheel')
    if os.path.exists(build_root):
        shutil.rmtree(build_root)
    os.makedirs(build_root)

    _stage_assets(build_root)
    _compile_modules(build_root, cythonize_enabled)

    dist_info_dir = os.path.join(build_root, f'{name}-{version}.dist-info')
    os.makedirs(dist_info_dir)
    _write_metadata(dist_info_dir, project)
    tag = _wheel_tag()
    _write_wheel_file(dist_info_dir, tag)

    wheel_name = f'{name}-{version}-{tag}.whl'
    wheel_path = os.path.join(wheel_directory, wheel_name)

    from wheel.wheelfile import WheelFile
    start = time.perf_counter()
    with WheelFile(wheel_path, 'w') as wf:
        wf.write_files(build_root)

    _report_time('packed the wheel', start)

    return wheel_name


def build_sdist(sdist_directory, config_settings=None):
    """
    Build the source distribution ``.tar.gz``.

    The files tracked by git are packed. If git cannot be run, everything in the
    repo except ``.git``, ``__pycache__`` and ``build`` folders is.

    :param sdist_directory: Folder the archive is written to.
    :type sdist_directory: str

    :param config_settings: PEP 517 settings; not used.
    :type config_settings: dict | None

    :returns: File name of the archive.
    :rtype: str
    """

    import subprocess
    import tarfile

    project = _load_project_metadata()
    prefix = f'{project["name"]}-{project["version"]}'

    try:
        result = subprocess.run(
            ['git', 'ls-files'], cwd=_REPO_ROOT, check=True,
            capture_output=True, text=True,
        )
        tracked = result.stdout.splitlines()
    except (subprocess.CalledProcessError, FileNotFoundError):
        tracked = []
        for root, dirs, files in os.walk(_REPO_ROOT):
            dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'build')]
            for name in files:
                tracked.append(
                    os.path.relpath(os.path.join(root, name), _REPO_ROOT)
                )

    sdist_name = f'{prefix}.tar.gz'
    sdist_path = os.path.join(sdist_directory, sdist_name)

    with tarfile.open(sdist_path, 'w:gz') as tar:
        for rel_path in tracked:
            tar.add(
                os.path.join(_REPO_ROOT, rel_path),
                arcname=os.path.join(prefix, rel_path),
            )

    return sdist_name
