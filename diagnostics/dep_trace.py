# © 2025-2026 Kevin G. Schlosser

"""Locate things in a Python codebase without grepping: what a file imports
and uses, where a type/class/function is defined, who calls it, and how
overrides relate to their superclass implementation.

Usage::

    python diagnostics/dep_trace.py <file_or_dir> [--depth shallow|deep] [--name PATTERN] [--local] [--json]
    python diagnostics/dep_trace.py <file_or_dir> --types        [--name PATTERN] [--json]
    python diagnostics/dep_trace.py <file_or_dir> --string-types [--name PATTERN] [--json]
    python diagnostics/dep_trace.py <file_or_dir> --calls        [--name PATTERN] [--json]
    python diagnostics/dep_trace.py <file_or_dir> --constructs   [--name PATTERN] [--json]
    python diagnostics/dep_trace.py <file_or_dir> --overrides    [--name PATTERN] [--json]
    python diagnostics/dep_trace.py <file_or_dir> --imported-by  [--name PATTERN] [--json]

``target`` (a file or directory) and the six mode flags (``--types``, ``--string-types``,
``--calls``, ``--constructs``, ``--overrides``, ``--imported-by``) can appear in any order on the command line. The filter
pattern for whichever mode(s) are active is always given via the separate ``--name PATTERN``
flag, never attached to a mode flag itself -- this is deliberate: an early version let the mode
flags optionally take their own trailing value (``--imported-by [NAME]``), but that is ambiguous
for argparse whenever ``target`` immediately follows the mode flag with no ``--name``/``--local``/
etc in between (argparse can't tell whether that bare word is the mode's optional value or the
positional ``target``, and silently consumes it as the former, leaving ``target`` unfilled).
Splitting the filter into its own always-named flag removes the ambiguity entirely, independent
of argument order.

Any combination of the six mode flags can be given together in one run, sharing the one
``--name`` filter -- e.g. ``--calls --overrides --name __init__`` runs both and reports both.
Each mode still runs exactly as it would alone (results are identical either way); only the
output shape changes once more than one mode is active: text output prints one ``== --mode ==``
labeled section per active mode, back to back, and ``--json`` output becomes a single object
keyed by mode name (``{"calls": [...], "overrides": [...]}``) instead of a bare array. With
exactly one mode active (or none), output is the flat single-mode form shown in the per-mode
sections below -- no wrapping, unchanged from before this existed. ``--calls`` and
``--overrides`` share one class-registry build when both are active in the same run, so
combining them costs one extra pass over the target, not two.

There used to be a separate ``--find`` mode for definition lookup, but it was nothing more than
"index everything and filter by NAME" -- exactly what ``--name`` alone already means. So: no mode
flag plus no ``--name`` is the default import-trace mode; no mode flag *with* ``--name`` is
definition-lookup (the old ``--find``) instead.

Import-trace mode (default, no mode flag and no ``--name``) lists, for every
``import``/``from ... import`` statement found, the specific attributes,
calls, and bare-name usages pulled from that import elsewhere in the file --
including references inside quoted TYPE_CHECKING-style forward-reference
annotations (e.g. ``Union["_somemodule.SomeClass", None]``), which a plain
``ast`` name walk would otherwise miss. ``--depth shallow`` lists just the
import statements themselves with no usage detail; ``--depth deep`` (the
default) is the full usage trace. ``--local`` restricts the report to
in-project imports -- relative imports, plus absolute imports whose
top-level package matches the scanned file's own top-level package
(auto-detected by walking up through ``__init__.py`` files) -- hiding
stdlib/third-party noise like ``numpy`` or ``PySide6``.

``--name PATTERN`` is matched with ``re.search`` (not exact/substring
equality) -- a plain literal like ``Housing3D`` behaves exactly like a
substring search since it has no special regex characters, but anything
with regex syntax (``^set_.*``, ``__(init|new)__``, ``Q.*Event$``) works too,
with no separate flag needed to "turn on" regex matching. Anchor with
``^``/``$`` for an exact match. Omitting ``--name`` entirely dumps everything
the active mode tracks, unfiltered.

Type-index mode (``--types``) scans function parameter/return annotations
and variable (``AnnAssign``) annotations and reports every location a given
type is used, e.g. "every function that takes a ``Housing3D`` parameter" --
handy when changing a class and needing to find every call site that would
need updating. Pass ``--types`` alone to dump the whole index, or add
``--name SomeClass`` to filter to types matching that pattern. Note that
``--types`` normalizes a quoted forward reference (``x: "Housing3D"``) and a
plain one (``x: Housing3D``) into the same entry -- it answers "where is
``Housing3D`` used as a type," not "was it quoted." Use ``--string-types``
when the quoting itself is what you're after.

String-type mode (``--string-types``) scans the exact same annotation
locations as ``--types`` (parameter/return annotations, ``AnnAssign``
variable annotations) but reports only the ones where a string literal is
doing the work of a type -- a forward reference, whether bare
(``x: "Housing3D"``) or nested inside a subscript (``Optional["Housing3D"]``,
``Dict[str, "Housing3D"]``, ``Union["A", "B"]``). Each result gives the
file:line of the literal itself, the enclosing function/variable, and the
full annotation source so you can see the quoting in context. Pass
``--string-types`` alone to dump every such site under the target, or add
``--name PATTERN`` to filter by the literal's text (e.g. ``--name Housing3D``)
or by anything else appearing in the unparsed annotation source.

Definition-lookup mode (no mode flag, but ``--name`` given) finds every
class/function/method definition whose name matches it, with its file:line
and signature -- "where is X defined," answered directly instead of
guessing at a grep pattern.

Call-site mode (``--calls``) finds every call to a function/method matching
``--name``. For ``self.X(...)``/``cls.X(...)``/``super().X(...)`` calls, it
also resolves the receiver against the class hierarchy (built from every
class found under the target) to report which class's implementation
actually runs -- the override, or a specific ancestor's, when one exists.
Calls through any other receiver expression are still listed but can't be
resolved statically (heuristic name match only).

Constructor-call mode (``--constructs``) finds every call that instantiates
a class defined under the target -- ``ClassName(...)`` or
``obj.ClassName(...)`` -- distinct from ``--calls``, which reports the same
call site but can't tell a constructor call apart from an ordinary function
call (both are just a bare-name ``ast.Call`` at the AST level). A name
matching zero classes under the target (a stdlib/third-party class, or a
plain function) isn't reported at all.

When several classes under the target share the called name (e.g. the
per-editor ``Housing`` classes), this mode doesn't just bail out to "could be
any of these" -- it traces the call site's own file-local import bindings
(the same ``from X import Y`` resolution ``--imported-by`` uses, followed
through re-export chains such as a package ``__init__.py``) to pin down
which *specific* one is actually in scope at that call site, exactly the way
Python itself would resolve the name. If that resolves to exactly one class,
only that one is reported; if the name is locally defined in the same file,
that local definition wins outright. Only when import tracing genuinely
can't pin one down (dynamic imports, star imports, or another already-
documented blind spot of this tool) does it fall back to listing every
same-named class under the target, so you at least see every candidate
instead of nothing.

Override-mapping mode (``--overrides``) takes ``--name`` as a class name or
a method name and reports every override relationship found: which
ancestor(s) define the same method, and whether the override calls
``super().method()`` (extends the base behavior) or not (fully shadows it).
Pass ``--overrides`` alone to dump every override relationship found under
the target.

Reverse-import mode (``--imported-by``) is the mirror image of the default
mode: instead of "what does this file import," it answers "who imports this
file." For every file under the target it resolves each
``import``/``from ... import`` statement (relative or absolute, including
``if TYPE_CHECKING:``-guarded ones, which are tagged as such) down to the
actual file it points at, then reports, per target file, every other file
that imports it and at which line. Pass ``--imported-by`` alone to dump the
whole reverse graph, or add ``--name`` to filter to one file -- it may match
a bare filename (``camera``), a path fragment (``gl/canvas_3d/camera.py``),
or a dotted module path (``harness_designer.gl.canvas_3d.camera``).

``--calls``, ``--constructs``, ``--overrides``, and ``--imported-by`` all build their picture
from every file under the given target, so point them at a directory (or
the whole package) for meaningful cross-file resolution -- a single file
only resolves against things defined/reachable in that same file.

If given a directory, recurses through it and reports on every ``*.py`` file
found.

Limitations: usage/calls reached only through ``getattr``/``setattr``,
``importlib``, or a star import (``from x import *``) can't be resolved
statically. Star imports are flagged as untraceable rather than silently
skipped; any ``getattr``/``setattr`` calls found in the file are flagged too
so you know where a blind spot might be hiding. Ancestor ordering is a
simple depth-first walk of written base order, not a full C3 linearization
-- an approximation that's exact for single inheritance and virtually all
non-diamond multiple inheritance, which covers ordinary mixin usage.
"""

import argparse
import ast
import contextlib
import io
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

_ANNOTATION_NOISE = {
    'None', 'Any', 'Union', '_Union', 'Optional', 'TYPE_CHECKING', 'Callable', 'ClassVar',
    'Final', 'Literal', 'list', 'dict', 'tuple', 'set', 'frozenset', 'type',
    'bool', 'int', 'float', 'str', 'bytes', 'bytearray', 'complex', 'object',
}


@dataclass
class Usage:
    """
    How one dotted chain of an imported name is used in a file.

    * count: number of uses
    * called: at least one use is a call
    * type_only: a use is inside a quoted annotation
    * lines: line numbers of the uses, without duplicates
    """

    count: int = 0
    called: bool = False
    type_only: bool = False
    lines: list[int] = field(default_factory=list)


@dataclass
class ImportBinding:
    """
    One name bound by an import statement.

    * local_name: the name the file refers to it by
    * module: module as written, relative imports keeping their leading dots
    * imported_name: name taken by ``from ... import``, ``None`` for ``import``
    * lineno: line of the import statement
    * is_type_checking: it is inside an ``if TYPE_CHECKING:`` block
    * usages: dotted chain to its :class:`Usage`
    """

    local_name: str
    module: str
    imported_name: str | None
    lineno: int
    is_type_checking: bool = False
    usages: dict[str, Usage] = field(default_factory=dict)


def _make_matcher(name_filter: str | None) -> Callable[[str], bool]:
    """
    Build the name filter predicate used by the modes.

    :param name_filter: Regular expression matched with :func:`re.search`; empty
                        or ``None`` accepts every name.
    :type name_filter: str | None

    :returns: A function that tells whether a name matches.
    :rtype: Callable[[str], bool]
    """

    if not name_filter:
        return lambda candidate: True
    pattern = re.compile(name_filter)
    return lambda candidate: pattern.search(candidate) is not None


def _module_name(node: ast.Import | ast.ImportFrom) -> str:
    """
    Return the module of a ``from`` import as written in the source.

    :param node: Import statement.
    :type node: ast.Import | ast.ImportFrom

    :returns: Leading dots plus module name; empty for a plain ``import``.
    :rtype: str
    """

    if isinstance(node, ast.ImportFrom):
        return '.' * node.level + (node.module or '')
    return ''


def _is_type_checking_test(test: ast.expr) -> bool:
    """
    Tell whether an ``if`` condition is ``TYPE_CHECKING``.

    :param test: Condition, a bare name or an attribute such as
                 ``typing.TYPE_CHECKING``.
    :type test: ast.expr

    :returns: ``True`` if it is.
    :rtype: bool
    """

    if isinstance(test, ast.Name) and test.id == 'TYPE_CHECKING':
        return True
    return isinstance(test, ast.Attribute) and test.attr == 'TYPE_CHECKING'


def _iter_module_level_imports(tree: ast.Module) -> list[tuple[ast.stmt, bool]]:
    """
    Collect the module level import statements of a file.

    ``if`` and ``try`` bodies are descended into, so ``if TYPE_CHECKING:`` and
    ``try`` / ``except ImportError`` guards are seen, but function and class
    scopes are not.

    :param tree: Parsed module.
    :type tree: ast.Module

    :returns: ``(statement, in_type_checking_block)`` pairs.
    :rtype: list[tuple[ast.stmt, bool]]
    """

    results: list[tuple[ast.stmt, bool]] = []

    def _walk(stmts: list[ast.stmt], type_checking: bool) -> None:
        """
        Add the imports of a list of statements to the results.

        :param stmts: Statements to look through.
        :type stmts: list[ast.stmt]

        :param type_checking: The statements are inside a ``TYPE_CHECKING`` branch.
        :type type_checking: bool
        """

        for stmt in stmts:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                results.append((stmt, type_checking))
            elif isinstance(stmt, ast.If):
                _walk(stmt.body, type_checking or _is_type_checking_test(stmt.test))
                _walk(stmt.orelse, type_checking)
            elif isinstance(stmt, ast.Try):
                _walk(stmt.body, type_checking)
                for handler in stmt.handlers:
                    _walk(handler.body, type_checking)
                _walk(stmt.orelse, type_checking)
                _walk(stmt.finalbody, type_checking)

    _walk(tree.body, False)
    return results


def _attach_parents(tree: ast.AST) -> None:
    """
    Give every node of a syntax tree a ``parent`` attribute.

    :param tree: Tree to annotate in place.
    :type tree: ast.AST
    """

    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            child.parent = parent


def _parse_file(path: Path) -> ast.Module | None:
    """
    Read and parse a Python file.

    A file that cannot be read or parsed is reported on stderr.

    :param path: File to parse.
    :type path: ~pathlib.Path

    :returns: The tree, or ``None`` if the file was skipped.
    :rtype: ast.Module | None
    """

    try:
        source = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        print(f'skipping {path}: {exc}', file=sys.stderr)
        return None

    try:
        return ast.parse(source, filename=str(path))
    except SyntaxError as exc:
        print(f'skipping {path}: {exc}', file=sys.stderr)
        return None


def collect_bindings(tree: ast.Module) -> tuple[dict[str, ImportBinding], list[tuple[int, str, bool]]]:
    """
    Collect the names bound by the module level imports.

    :param tree: Parsed module.
    :type tree: ast.Module

    :returns: Local name to :class:`ImportBinding`, and the star imports as
              ``(lineno, module, in_type_checking_block)``.
    :rtype: tuple[dict[str, ImportBinding], list[tuple[int, str, bool]]]
    """

    bindings: dict[str, ImportBinding] = {}
    star_imports: list[tuple[int, str, bool]] = []

    for node, is_type_checking in _iter_module_level_imports(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    local_name = alias.asname
                else:
                    local_name = alias.name.split('.')[0]
                bindings[local_name] = ImportBinding(
                    local_name=local_name,
                    module=alias.name,
                    imported_name=None,
                    lineno=node.lineno,
                    is_type_checking=is_type_checking,
                )
        elif isinstance(node, ast.ImportFrom):
            module = _module_name(node)
            for alias in node.names:
                if alias.name == '*':
                    star_imports.append((node.lineno, module, is_type_checking))
                    continue
                local_name = alias.asname or alias.name
                bindings[local_name] = ImportBinding(
                    local_name=local_name,
                    module=module,
                    imported_name=alias.name,
                    lineno=node.lineno,
                    is_type_checking=is_type_checking,
                )

    return bindings, star_imports


def _record_chain(name_node: ast.Name, bindings: dict[str, ImportBinding], type_only: bool, lineno: int) -> None:
    """
    Record one use of an imported name with its trailing attributes.

    :param name_node: Name node of an imported name, with parents attached.
    :type name_node: ast.Name

    :param bindings: Import bindings; the one of this name is updated.
    :type bindings: dict[str, ImportBinding]

    :param type_only: The use is inside a quoted annotation.
    :type type_only: bool

    :param lineno: Line of the use.
    :type lineno: int
    """

    binding = bindings[name_node.id]
    parts = [name_node.id]
    current: ast.AST = name_node
    parent = getattr(current, 'parent', None)

    while isinstance(parent, ast.Attribute) and parent.value is current:
        parts.append(parent.attr)
        current = parent
        parent = getattr(current, 'parent', None)

    chain = '.'.join(parts)
    called = isinstance(parent, ast.Call) and parent.func is current

    usage = binding.usages.setdefault(chain, Usage())
    usage.count += 1
    if called:
        usage.called = True
    if type_only:
        usage.type_only = True
    if lineno not in usage.lines:
        usage.lines.append(lineno)


def _record_usages(tree: ast.AST, bindings: dict[str, ImportBinding], type_only: bool) -> None:
    """
    Record every read of an imported name in a tree.

    :param tree: Tree with parents attached.
    :type tree: ast.AST

    :param bindings: Import bindings to update.
    :type bindings: dict[str, ImportBinding]

    :param type_only: Mark the uses as type only.
    :type type_only: bool
    """

    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in bindings:
            _record_chain(node, bindings, type_only, getattr(node, 'lineno', -1))


def _scan_string_annotations(tree: ast.Module, bindings: dict[str, ImportBinding]) -> None:
    """
    Record the imported names used inside quoted annotations.

    String constants in parameter, return and variable annotations are parsed as
    expressions, which a plain walk of the tree would miss.

    :param tree: Parsed module.
    :type tree: ast.Module

    :param bindings: Import bindings to update.
    :type bindings: dict[str, ImportBinding]
    """

    annotation_nodes: list[ast.AST] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            all_args = [*args.posonlyargs, *args.args, *args.kwonlyargs]
            if args.vararg:
                all_args.append(args.vararg)
            if args.kwarg:
                all_args.append(args.kwarg)
            for arg in all_args:
                if arg.annotation is not None:
                    annotation_nodes.append(arg.annotation)
            if node.returns is not None:
                annotation_nodes.append(node.returns)
        elif isinstance(node, ast.AnnAssign):
            annotation_nodes.append(node.annotation)

    for annotation in annotation_nodes:
        for sub in ast.walk(annotation):
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                try:
                    parsed = ast.parse(sub.value, mode='eval')
                except SyntaxError:
                    continue
                _attach_parents(parsed)
                for inner in ast.walk(parsed):
                    if isinstance(inner, ast.Name):
                        inner.lineno = getattr(sub, 'lineno', annotation.lineno)
                _record_usages(parsed, bindings, type_only=True)


@dataclass
class TypeUsage:
    """
    One place a type is named in an annotation.

    * chain: dotted type name
    * file: file path
    * qualname: dotted name of the enclosing function or class
    * role: ``'param'``, ``'return'`` or ``'variable'``
    * member: parameter or variable name, ``None`` for a return
    * lineno: line number
    """

    chain: str
    file: str
    qualname: str
    role: str
    member: str | None
    lineno: int


def _qualname(node: ast.AST) -> str:
    """
    Return the dotted name of the classes and functions around a node.

    The node itself is included if it is one.

    :param node: Node with parents attached.
    :type node: ast.AST

    :returns: For example ``Housing3D.set_position``; empty at module level.
    :rtype: str
    """

    parts: list[str] = []
    current: ast.AST | None = node

    while current is not None:
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            parts.append(current.name)
        current = getattr(current, 'parent', None)

    return '.'.join(reversed(parts))


def _annotation_chains(annotation: ast.AST) -> set[str]:
    """
    Find the dotted type names in an annotation, quoted ones included.

    Builtins and typing names in ``_ANNOTATION_NOISE`` are left out.

    :param annotation: Annotation expression with parents attached.
    :type annotation: ast.AST

    :returns: The dotted names.
    :rtype: set[str]
    """

    chains: set[str] = set()

    for node in ast.walk(annotation):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:
                parsed = ast.parse(node.value, mode='eval')
            except SyntaxError:
                continue
            _attach_parents(parsed)
            chains |= _annotation_chains(parsed)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            parts = [node.id]
            current: ast.AST = node
            parent = getattr(current, 'parent', None)
            while isinstance(parent, ast.Attribute) and parent.value is current:
                parts.append(parent.attr)
                current = parent
                parent = getattr(current, 'parent', None)
            chains.add('.'.join(parts))

    return {chain for chain in chains if chain.split('.')[0] not in _ANNOTATION_NOISE}


def collect_type_usages(tree: ast.Module, file_path: str) -> list[TypeUsage]:
    """
    Collect every annotated type of a file.

    :param tree: Parsed module with parents attached.
    :type tree: ast.Module

    :param file_path: File path stored in the results.
    :type file_path: str

    :returns: One entry per type per annotation.
    :rtype: list[TypeUsage]
    """

    usages: list[TypeUsage] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qualname = _qualname(node)
            args = node.args
            all_args = [*args.posonlyargs, *args.args, *args.kwonlyargs]
            if args.vararg:
                all_args.append(args.vararg)
            if args.kwarg:
                all_args.append(args.kwarg)

            for arg in all_args:
                if arg.annotation is None:
                    continue
                for chain in _annotation_chains(arg.annotation):
                    usages.append(TypeUsage(chain, file_path, qualname, 'param', arg.arg, arg.lineno))

            if node.returns is not None:
                for chain in _annotation_chains(node.returns):
                    usages.append(TypeUsage(chain, file_path, qualname, 'return', None, node.returns.lineno))

        elif isinstance(node, ast.AnnAssign):
            qualname = _qualname(node.parent) if getattr(node, 'parent', None) is not None else ''
            if isinstance(node.target, ast.Name):
                target_name = node.target.id
            elif isinstance(node.target, ast.Attribute):
                target_name = node.target.attr
            else:
                target_name = None
            for chain in _annotation_chains(node.annotation):
                usages.append(TypeUsage(chain, file_path, qualname, 'variable', target_name, node.lineno))

    return usages


@dataclass
class StringTypeUsage:
    """
    One string literal used as part of a type annotation.

    * file: file path
    * qualname: dotted name of the enclosing function or class
    * role: ``'param'``, ``'return'`` or ``'variable'``
    * member: parameter or variable name, ``None`` for a return
    * lineno: line of the literal
    * literal: text of the string
    * annotation_source: the whole annotation as source text
    """

    file: str
    qualname: str
    role: str
    member: str | None
    lineno: int
    literal: str
    annotation_source: str


def _string_constants_in_annotation(annotation: ast.AST) -> list[ast.Constant]:
    """
    Return the string constants anywhere inside an annotation.

    :param annotation: Annotation expression.
    :type annotation: ast.AST

    :returns: The constant nodes.
    :rtype: list[ast.Constant]
    """

    return [
        node for node in ast.walk(annotation)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


def collect_string_type_usages(tree: ast.Module, file_path: str) -> list[StringTypeUsage]:
    """
    Collect the annotations of a file that contain string literals.

    :param tree: Parsed module with parents attached.
    :type tree: ast.Module

    :param file_path: File path stored in the results.
    :type file_path: str

    :returns: One entry per string literal.
    :rtype: list[StringTypeUsage]
    """

    usages: list[StringTypeUsage] = []

    def _record(annotation: ast.AST, qualname: str, role: str, member: str | None) -> None:
        """
        Add an entry for every string literal in one annotation.

        :param annotation: Annotation expression.
        :type annotation: ast.AST

        :param qualname: Dotted name of the enclosing scope.
        :type qualname: str

        :param role: ``'param'``, ``'return'`` or ``'variable'``.
        :type role: str

        :param member: Parameter or variable name, or ``None``.
        :type member: str | None
        """

        try:
            annotation_source = ast.unparse(annotation)
        except Exception:
            annotation_source = ''
        for const in _string_constants_in_annotation(annotation):
            usages.append(StringTypeUsage(
                file=file_path,
                qualname=qualname,
                role=role,
                member=member,
                lineno=getattr(const, 'lineno', annotation.lineno),
                literal=const.value,
                annotation_source=annotation_source,
            ))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            qualname = _qualname(node)
            args = node.args
            all_args = [*args.posonlyargs, *args.args, *args.kwonlyargs]
            if args.vararg:
                all_args.append(args.vararg)
            if args.kwarg:
                all_args.append(args.kwarg)

            for arg in all_args:
                if arg.annotation is not None:
                    _record(arg.annotation, qualname, 'param', arg.arg)

            if node.returns is not None:
                _record(node.returns, qualname, 'return', None)

        elif isinstance(node, ast.AnnAssign):
            qualname = _qualname(node.parent) if getattr(node, 'parent', None) is not None else ''
            if isinstance(node.target, ast.Name):
                target_name = node.target.id
            elif isinstance(node.target, ast.Attribute):
                target_name = node.target.attr
            else:
                target_name = None
            _record(node.annotation, qualname, 'variable', target_name)

    return usages


def _find_getattr_setattr(tree: ast.Module) -> list[int]:
    """
    Find the lines that call ``getattr`` or ``setattr``.

    :param tree: Parsed module.
    :type tree: ast.Module

    :returns: The line numbers, sorted and without duplicates.
    :rtype: list[int]
    """

    lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ('getattr', 'setattr'):
                lines.append(node.lineno)
    return sorted(set(lines))


def _local_package_name(path: Path) -> str | None:
    """
    Return the name of the top level package that holds a file.

    The folders above the file are walked while they have an ``__init__.py``.

    :param path: File path.
    :type path: ~pathlib.Path

    :returns: The package name, or ``None`` if the file is not in a package.
    :rtype: str | None
    """

    current = path.resolve().parent
    package_name = None
    while (current / '__init__.py').exists():
        package_name = current.name
        current = current.parent
    return package_name


def _is_local_module(module: str, local_package: str | None) -> bool:
    """
    Tell whether an imported module belongs to the project.

    :param module: Module as written in the import.
    :type module: str

    :param local_package: Top level package of the importing file, or ``None``.
    :type local_package: str | None

    :returns: ``True`` for relative imports and imports rooted at that package.
    :rtype: bool
    """

    if module.startswith('.'):
        return True
    if local_package is None:
        return False
    return module.split('.')[0] == local_package


def analyze_file(path: Path) -> dict | None:
    """
    Trace what a file imports and how each import is used.

    :param path: File to analyse.
    :type path: ~pathlib.Path

    :returns: A dict with ``file``, ``local_package``, ``bindings``,
              ``star_imports`` and ``dynamic_lines``, or ``None`` if the file
              could not be parsed.
    :rtype: dict | None
    """

    tree = _parse_file(path)
    if tree is None:
        return None
    _attach_parents(tree)

    bindings, star_imports = collect_bindings(tree)
    _record_usages(tree, bindings, type_only=False)
    _scan_string_annotations(tree, bindings)
    dynamic_lines = _find_getattr_setattr(tree)

    return {
        'file': str(path),
        'local_package': _local_package_name(path),
        'bindings': bindings,
        'star_imports': star_imports,
        'dynamic_lines': dynamic_lines,
    }


def _format_usage_kind(usage: Usage) -> str:
    """
    Label a usage for the text report.

    :param usage: Usage to label.
    :type usage: Usage

    :returns: ``'called'``, ``'type-only'`` or ``'attr'``.
    :rtype: str
    """

    if usage.called:
        return 'called'
    if usage.type_only:
        return 'type-only'
    return 'attr'


def print_report(result: dict, depth: str, local_only: bool = False) -> None:
    """
    Print the import trace of one file.

    :param result: Result of :func:`analyze_file`.
    :type result: dict

    :param depth: ``'shallow'`` lists the imports only; ``'deep'`` adds their
                  uses.
    :type depth: str

    :param local_only: The result was filtered to local imports; only changes the
                       "nothing found" message.
    :type local_only: bool
    """

    print(f'== {result["file"]} ==')

    bindings: dict[str, ImportBinding] = result['bindings']
    if not bindings and not result['star_imports']:
        if local_only:
            print('  (no local imports found)')
        else:
            print('  (no imports found)')

    for binding in sorted(bindings.values(), key=lambda b: b.lineno):
        if binding.imported_name:
            source_desc = f'from {binding.module} import {binding.imported_name}'
        else:
            source_desc = f'import {binding.module}'
        if binding.local_name not in (binding.imported_name, binding.module):
            source_desc += f' as {binding.local_name}'

        if binding.is_type_checking:
            source_desc += '  [TYPE_CHECKING]'

        print(f'Line {binding.lineno}: {source_desc}')

        if depth == 'shallow':
            continue

        if not binding.usages:
            print('    (unused)')
            continue

        for chain, usage in sorted(binding.usages.items()):
            kind = _format_usage_kind(usage)
            lines_desc = ', '.join(str(n) for n in sorted(usage.lines)[:10])
            if len(usage.lines) > 10:
                lines_desc += ', ...'
            print(f'    {chain:<40} {kind:<10} x{usage.count:<4} lines {lines_desc}')

    for lineno, module, is_type_checking in result['star_imports']:
        tag = '  [TYPE_CHECKING]' if is_type_checking else ''
        print(f'Line {lineno}: from {module} import *  -- UNTRACEABLE (star import){tag}')

    if depth == 'deep' and result['dynamic_lines']:
        lines_desc = ', '.join(str(n) for n in result['dynamic_lines'])
        print(f'  note: getattr/setattr used at lines {lines_desc} -- may use imports not detected above')

    print()


def result_to_json(result: dict) -> dict:
    """
    Convert the result of one file to JSON serializable data.

    :param result: Result of :func:`analyze_file`.
    :type result: dict

    :returns: The data.
    :rtype: dict
    """

    bindings_out = {}
    for local_name, binding in result['bindings'].items():
        bindings_out[local_name] = {
            'module': binding.module,
            'imported_name': binding.imported_name,
            'lineno': binding.lineno,
            'is_type_checking': binding.is_type_checking,
            'usages': {
                chain: {
                    'count': usage.count,
                    'called': usage.called,
                    'type_only': usage.type_only,
                    'lines': sorted(usage.lines),
                }
                for chain, usage in binding.usages.items()
            },
        }

    return {
        'file': result['file'],
        'local_package': result['local_package'],
        'bindings': bindings_out,
        'star_imports': [
            {'lineno': lineno, 'module': module, 'is_type_checking': is_type_checking}
            for lineno, module, is_type_checking in result['star_imports']
        ],
        'dynamic_lines': result['dynamic_lines'],
    }


def _matches_type_filter(chain: str, name_filter: str) -> bool:
    """
    Tell whether a type name matches the filter.

    :param chain: Dotted type name.
    :type chain: str

    :param name_filter: Regular expression.
    :type name_filter: str

    :returns: ``True`` if it matches anywhere.
    :rtype: bool
    """

    return re.search(name_filter, chain) is not None


def print_type_report(all_usages: list[TypeUsage], name_filter: str | None) -> None:
    """
    Print the type usages grouped by type name.

    :param all_usages: Usages from :func:`collect_type_usages`.
    :type all_usages: list[TypeUsage]

    :param name_filter: Regular expression on the type name, or ``None``.
    :type name_filter: str | None
    """

    if name_filter:
        matches = [u for u in all_usages if _matches_type_filter(u.chain, name_filter)]
        grouped: dict[str, list[TypeUsage]] = {}
        for usage in matches:
            grouped.setdefault(usage.chain, []).append(usage)
    else:
        grouped = {}
        for usage in all_usages:
            grouped.setdefault(usage.chain, []).append(usage)

    if not grouped:
        print(f'no type usages found matching {name_filter!r}' if name_filter else 'no annotated types found')
        return

    for chain in sorted(grouped):
        usages = sorted(grouped[chain], key=lambda u: (u.file, u.lineno))
        print(f'{chain}  (used {len(usages)}x)')
        for usage in usages:
            if usage.role == 'param':
                desc = f'{usage.qualname}(param {usage.member})'
            elif usage.role == 'return':
                desc = f'{usage.qualname}(return)'
            else:
                desc = f'{usage.qualname} (variable {usage.member})'
            print(f'  {usage.file}:{usage.lineno}  {desc}')
        print()


def type_usages_to_json(all_usages: list[TypeUsage], name_filter: str | None) -> list[dict]:
    """
    Convert type usages to JSON serializable data.

    :param all_usages: Usages from :func:`collect_type_usages`.
    :type all_usages: list[TypeUsage]

    :param name_filter: Regular expression on the type name, or ``None``.
    :type name_filter: str | None

    :returns: One dict per matching usage.
    :rtype: list[dict]
    """

    if name_filter:
        matches = [u for u in all_usages if _matches_type_filter(u.chain, name_filter)]
    else:
        matches = all_usages

    return [
        {
            'chain': usage.chain,
            'file': usage.file,
            'qualname': usage.qualname,
            'role': usage.role,
            'member': usage.member,
            'lineno': usage.lineno,
        }
        for usage in matches
    ]


def _matches_string_type_filter(usage: StringTypeUsage, name_filter: str) -> bool:
    """
    Tell whether a string type usage matches the filter.

    :param usage: Usage to test.
    :type usage: StringTypeUsage

    :param name_filter: Regular expression, searched in the literal and in the
                        annotation source.
    :type name_filter: str

    :returns: ``True`` if either matches.
    :rtype: bool
    """

    pattern = re.compile(name_filter)
    return pattern.search(usage.literal) is not None or pattern.search(usage.annotation_source) is not None


def print_string_type_report(usages: list[StringTypeUsage], name_filter: str | None) -> None:
    """
    Print the string literal annotations.

    :param usages: Usages from :func:`collect_string_type_usages`.
    :type usages: list[StringTypeUsage]

    :param name_filter: Regular expression, or ``None``.
    :type name_filter: str | None
    """

    if name_filter:
        matches = [u for u in usages if _matches_string_type_filter(u, name_filter)]
    else:
        matches = usages

    if not matches:
        print(
            f'no string-literal type annotations found matching {name_filter!r}'
            if name_filter else 'no string-literal type annotations found'
        )
        return

    for u in sorted(matches, key=lambda u: (u.file, u.lineno)):
        if u.role == 'param':
            desc = f'{u.qualname}(param {u.member})'
        elif u.role == 'return':
            desc = f'{u.qualname}(return)'
        else:
            desc = f'{u.qualname} (variable {u.member})'
        print(f'{u.file}:{u.lineno}  {desc}')
        print(f'    {u.annotation_source}   -- literal: {u.literal!r}')

    print()


def string_type_usages_to_json(usages: list[StringTypeUsage], name_filter: str | None) -> list[dict]:
    """
    Convert string type usages to JSON serializable data.

    :param usages: Usages from :func:`collect_string_type_usages`.
    :type usages: list[StringTypeUsage]

    :param name_filter: Regular expression, or ``None``.
    :type name_filter: str | None

    :returns: One dict per matching usage.
    :rtype: list[dict]
    """

    if name_filter:
        matches = [u for u in usages if _matches_string_type_filter(u, name_filter)]
    else:
        matches = usages

    return [
        {
            'file': u.file,
            'qualname': u.qualname,
            'role': u.role,
            'member': u.member,
            'lineno': u.lineno,
            'literal': u.literal,
            'annotation_source': u.annotation_source,
        }
        for u in matches
    ]


def _dotted_name(node: ast.AST) -> str | None:
    """
    Return the dotted name of a base class expression.

    Subscripts are dropped, so ``Base[int]`` gives ``Base``.

    :param node: Expression.
    :type node: ast.AST

    :returns: The name, or ``None`` if the expression is not a name.
    :rtype: str | None
    """

    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted_name(node.value)
        if base is None:
            return node.attr
        return f'{base}.{node.attr}'
    if isinstance(node, ast.Subscript):
        return _dotted_name(node.value)
    return None


@dataclass
class ClassInfo:
    """
    What is known about one class definition.

    * name: class name
    * file: file path
    * lineno: line of the class
    * base_chains: dotted names of the bases as written
    * methods: method name to its function node
    """

    name: str
    file: str
    lineno: int
    base_chains: list[str]
    methods: dict[str, ast.AST]


def build_class_registry(paths: list[Path]) -> dict[str, list[ClassInfo]]:
    """
    Index every class defined in a set of files.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :returns: Class name to every class of that name.
    :rtype: dict[str, list[ClassInfo]]
    """

    registry: dict[str, list[ClassInfo]] = {}

    for path in paths:
        tree = _parse_file(path)
        if tree is None:
            continue
        _attach_parents(tree)

        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue

            base_chains = [chain for base in node.bases if (chain := _dotted_name(base)) is not None]
            methods = {
                item.name: item
                for item in node.body
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            info = ClassInfo(node.name, str(path), node.lineno, base_chains, methods)
            registry.setdefault(node.name, []).append(info)

    return registry


def _resolve_base(base_chain: str, registry: dict[str, list[ClassInfo]]) -> list[ClassInfo]:
    """
    Find the classes a base class expression may refer to.

    Only the last component of the name is matched.

    :param base_chain: Dotted base name.
    :type base_chain: str

    :param registry: Class registry.
    :type registry: dict[str, list[ClassInfo]]

    :returns: The matching classes, empty for a base outside the target.
    :rtype: list[ClassInfo]
    """

    return registry.get(base_chain.split('.')[-1], [])


def _ancestors(info: ClassInfo, registry: dict[str, list[ClassInfo]], _seen: set[int] | None = None) -> list[ClassInfo]:
    """
    Return the ancestors of a class, depth first in the order bases are written.

    This is not a full C3 linearization.

    :param info: Class to start from.
    :type info: ClassInfo

    :param registry: Class registry.
    :type registry: dict[str, list[ClassInfo]]

    :param _seen: Ids of classes already listed, used by the recursion.
    :type _seen: set[int] | None

    :returns: The ancestor classes.
    :rtype: list[ClassInfo]
    """

    if _seen is None:
        _seen = set()

    result: list[ClassInfo] = []
    for base_chain in info.base_chains:
        for candidate in _resolve_base(base_chain, registry):
            if id(candidate) in _seen:
                continue
            _seen.add(id(candidate))
            result.append(candidate)
            result.extend(_ancestors(candidate, registry, _seen))

    return result


def _enclosing_class(node: ast.AST) -> ast.ClassDef | None:
    """
    Return the nearest class around a node.

    :param node: Node with parents attached.
    :type node: ast.AST

    :returns: The class node, or ``None``.
    :rtype: ast.ClassDef | None
    """

    current = getattr(node, 'parent', None)
    while current is not None:
        if isinstance(current, ast.ClassDef):
            return current
        current = getattr(current, 'parent', None)
    return None


# ---------------------------------------------------------------------------
# definition index (default mode when --name is given with no other mode flag)
# ---------------------------------------------------------------------------

@dataclass
class DefInfo:
    """
    One class, function or method definition.

    * name: bare name
    * kind: ``'class'``, ``'function'`` or ``'method'``
    * qualname: dotted name
    * file: file path
    * lineno: line number
    * header: the ``class`` or ``def`` line rebuilt from the tree
    """

    name: str
    kind: str
    qualname: str
    file: str
    lineno: int
    header: str


def _function_header(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """
    Rebuild the ``def`` line of a function, without decorators.

    :param node: Function node.
    :type node: ast.FunctionDef | ast.AsyncFunctionDef

    :returns: The header with its signature.
    :rtype: str
    """

    prefix = 'async def' if isinstance(node, ast.AsyncFunctionDef) else 'def'
    args_text = ast.unparse(node.args)
    ret_text = f' -> {ast.unparse(node.returns)}' if node.returns is not None else ''
    return f'{prefix} {node.name}({args_text}){ret_text}:'


def _class_header(node: ast.ClassDef) -> str:
    """
    Rebuild the ``class`` line of a class, with bases and keywords.

    :param node: Class node.
    :type node: ast.ClassDef

    :returns: The header.
    :rtype: str
    """

    parts = [ast.unparse(base) for base in node.bases]
    parts += [f'{kw.arg}={ast.unparse(kw.value)}' for kw in node.keywords]
    bases_text = ', '.join(parts)
    if bases_text:
        return f'class {node.name}({bases_text}):'
    return f'class {node.name}:'


def collect_definitions(paths: list[Path], name_filter: str) -> list[DefInfo]:
    """
    Find the classes, functions and methods whose name matches.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :param name_filter: Regular expression on the bare name.
    :type name_filter: str

    :returns: The matching definitions.
    :rtype: list[DefInfo]
    """

    matcher = _make_matcher(name_filter)
    results: list[DefInfo] = []

    for path in paths:
        tree = _parse_file(path)
        if tree is None:
            continue
        _attach_parents(tree)

        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                if not matcher(node.name):
                    continue
                results.append(DefInfo(node.name, 'class', _qualname(node), str(path), node.lineno, _class_header(node)))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not matcher(node.name):
                    continue
                kind = 'method' if isinstance(node.parent, ast.ClassDef) else 'function'
                results.append(DefInfo(node.name, kind, _qualname(node), str(path), node.lineno, _function_header(node)))

    return results


def print_def_report(defs: list[DefInfo], name_filter: str | None) -> None:
    """
    Print the definitions found.

    :param defs: Definitions from :func:`collect_definitions`.
    :type defs: list[DefInfo]

    :param name_filter: Filter used, shown when nothing was found.
    :type name_filter: str | None
    """

    if not defs:
        print(f'no definitions found matching {name_filter!r}' if name_filter else 'no definitions found')
        return

    for d in sorted(defs, key=lambda d: (d.file, d.lineno)):
        print(f'{d.file}:{d.lineno}  [{d.kind}] {d.qualname}')
        print(f'    {d.header}')


def defs_to_json(defs: list[DefInfo]) -> list[dict]:
    """
    Convert definitions to JSON serializable data.

    :param defs: Definitions from :func:`collect_definitions`.
    :type defs: list[DefInfo]

    :returns: One dict per definition.
    :rtype: list[dict]
    """

    return [
        {'name': d.name, 'kind': d.kind, 'qualname': d.qualname, 'file': d.file, 'lineno': d.lineno, 'header': d.header}
        for d in defs
    ]


# ---------------------------------------------------------------------------
# --calls: reverse call-site index, with self/super resolution
# ---------------------------------------------------------------------------

@dataclass
class CallSite:
    """
    One call expression.

    * name: name of the function or method called
    * file: file path
    * lineno: line of the call
    * caller_qualname: dotted name of the enclosing scope
    * receiver_kind: ``'function'``, ``'self'``, ``'cls'``, ``'super'`` or
                     ``'other'``
    * receiver_desc: source text of the receiver
    * resolved_class: class whose method runs, if it could be resolved
    * resolved_file: file of that method
    * resolved_lineno: line of that method
    """

    name: str
    file: str
    lineno: int
    caller_qualname: str
    receiver_kind: str
    receiver_desc: str
    resolved_class: str | None = None
    resolved_file: str | None = None
    resolved_lineno: int | None = None


def _resolve_receiver(node: ast.Call, method_name: str, receiver_kind: str, registry: dict[str, list[ClassInfo]]) -> ClassInfo | None:
    """
    Find which class's method a ``self``, ``cls`` or ``super()`` call runs.

    :param node: Call node with parents attached.
    :type node: ast.Call

    :param method_name: Name of the method called.
    :type method_name: str

    :param receiver_kind: ``'self'``, ``'cls'`` or ``'super'``.
    :type receiver_kind: str

    :param registry: Class registry.
    :type registry: dict[str, list[ClassInfo]]

    :returns: The class that defines the method, or ``None`` if it cannot be
              resolved, including when two classes share the enclosing class's
              name.
    :rtype: ClassInfo | None
    """

    enclosing = _enclosing_class(node)
    if enclosing is None or enclosing.name not in registry:
        return None

    candidates = registry[enclosing.name]
    if len(candidates) != 1:
        return None
    info = candidates[0]

    if receiver_kind == 'super':
        chain = _ancestors(info, registry)
    else:
        chain = [info] + _ancestors(info, registry)

    for candidate in chain:
        if method_name in candidate.methods:
            return candidate

    return None


def collect_calls(paths: list[Path], name_filter: str, registry: dict[str, list[ClassInfo]]) -> list[CallSite]:
    """
    Find the calls whose function or method name matches.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :param name_filter: Regular expression on the name; empty for every call.
    :type name_filter: str

    :param registry: Class registry, used to resolve ``self`` / ``super()``
                     calls.
    :type registry: dict[str, list[ClassInfo]]

    :returns: The call sites.
    :rtype: list[CallSite]
    """

    matcher = _make_matcher(name_filter)
    results: list[CallSite] = []

    for path in paths:
        tree = _parse_file(path)
        if tree is None:
            continue
        _attach_parents(tree)

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue

            func = node.func
            if isinstance(func, ast.Name):
                if not matcher(func.id):
                    continue
                results.append(CallSite(func.id, str(path), node.lineno, _qualname(node), 'function', ''))
                continue

            if not isinstance(func, ast.Attribute):
                continue
            if not matcher(func.attr):
                continue

            value = func.value
            if isinstance(value, ast.Name) and value.id == 'self':
                receiver_kind = 'self'
            elif isinstance(value, ast.Name) and value.id == 'cls':
                receiver_kind = 'cls'
            elif isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == 'super':
                receiver_kind = 'super'
            else:
                receiver_kind = 'other'

            try:
                receiver_desc = ast.unparse(value)
            except Exception:
                receiver_desc = ''

            call_site = CallSite(func.attr, str(path), node.lineno, _qualname(node), receiver_kind, receiver_desc)

            if receiver_kind in ('self', 'cls', 'super'):
                resolved = _resolve_receiver(node, func.attr, receiver_kind, registry)
                if resolved is not None:
                    call_site.resolved_class = resolved.name
                    call_site.resolved_file = resolved.file
                    call_site.resolved_lineno = resolved.methods[func.attr].lineno

            results.append(call_site)

    return results


def print_calls_report(call_sites: list[CallSite], name_filter: str | None) -> None:
    """
    Print the call sites and what they resolve to.

    :param call_sites: Sites from :func:`collect_calls`.
    :type call_sites: list[CallSite]

    :param name_filter: Filter used, shown when nothing was found.
    :type name_filter: str | None
    """

    if not call_sites:
        print(f'no calls found matching {name_filter!r}' if name_filter else 'no calls found')
        return

    for cs in sorted(call_sites, key=lambda c: (c.file, c.lineno)):
        receiver = f'{cs.receiver_desc}.' if cs.receiver_desc else ''
        print(f'{cs.file}:{cs.lineno}  in {cs.caller_qualname}  [{cs.receiver_kind}]  {receiver}{cs.name}(...)')
        if cs.resolved_class:
            print(f'    -> resolves to {cs.resolved_class}.{cs.name}  {cs.resolved_file}:{cs.resolved_lineno}')

    print()


def calls_to_json(call_sites: list[CallSite]) -> list[dict]:
    """
    Convert call sites to JSON serializable data.

    :param call_sites: Sites from :func:`collect_calls`.
    :type call_sites: list[CallSite]

    :returns: One dict per call site.
    :rtype: list[dict]
    """

    return [
        {
            'name': cs.name,
            'file': cs.file,
            'lineno': cs.lineno,
            'caller_qualname': cs.caller_qualname,
            'receiver_kind': cs.receiver_kind,
            'receiver_desc': cs.receiver_desc,
            'resolved_class': cs.resolved_class,
            'resolved_file': cs.resolved_file,
            'resolved_lineno': cs.resolved_lineno,
        }
        for cs in call_sites
    ]


# ---------------------------------------------------------------------------
# --constructs: constructor-call sites (class instantiations, distinct from
# --calls, which can't tell a constructor call apart from an ordinary one)
# ---------------------------------------------------------------------------

@dataclass
class ConstructSite:
    """
    One call that instantiates a class.

    * class_name: name of the class
    * file: file path of the call
    * lineno: line of the call
    * caller_qualname: dotted name of the enclosing scope
    * class_locations: ``(file, lineno)`` of the class meant, or of every class
                       of that name when it could not be pinned down
    """

    class_name: str
    file: str
    lineno: int
    caller_qualname: str
    class_locations: list[tuple[str, int]] = field(default_factory=list)


def _build_import_resolution_map(path: Path, module_index: dict[str, Path]) -> dict[str, Path]:
    """
    Map each name a file imports to the file it comes from.

    For ``from X import Y`` that is the submodule, for ``import X [as Y]`` the
    module file. It resolves the same way ``--imported-by`` does but is keyed by
    the local name a call site would use.

    Unlike ``--imported-by``, which only reads module level imports, the whole
    file is walked, function bodies included. This codebase often imports inside
    a function to avoid a circular import, and a name bound that way would
    otherwise be reported as ambiguous.

    :param path: File whose imports are resolved.
    :type path: ~pathlib.Path

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :returns: Local name to file path; empty if the file cannot be parsed.
    :rtype: dict[str, ~pathlib.Path]
    """

    tree = _parse_file(path)
    if tree is None:
        return {}

    importing_module = _module_path_for_file(path)
    resolution: dict[str, Path] = {}

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in module_index:
                    local_name = alias.asname or alias.name.split('.')[0]
                    resolution[local_name] = module_index[alias.name]
        elif isinstance(node, ast.ImportFrom):
            for imported_name, target_path in _resolve_from_import(node, path, importing_module, module_index):
                if imported_name == '*':
                    continue
                matching_alias = next((a for a in node.names if a.name == imported_name), None)
                local_name = matching_alias.asname if matching_alias and matching_alias.asname else imported_name
                resolution[local_name] = target_path

    return resolution


def _resolve_construct_target(
    path: Path,
    class_name: str,
    module_qualifier: str | None,
    import_maps: dict[str, dict[str, Path]],
    module_index: dict[str, Path],
    candidates: list[ClassInfo],
) -> ClassInfo | None:
    """
    Pick the one class a constructor call refers to.

    Several classes under the target may share a name. This file's own import
    bindings are followed, through re-export chains such as a package
    ``__init__.py``, the way Python would resolve the name. A class defined in
    the calling file wins for a bare name.

    :param path: File that holds the call.
    :type path: ~pathlib.Path

    :param class_name: Name being called.
    :type class_name: str

    :param module_qualifier: ``obj`` of an ``obj.ClassName(...)`` call, or
                             ``None``.
    :type module_qualifier: str | None

    :param import_maps: Per file results of
                        :func:`_build_import_resolution_map`, filled as needed.
    :type import_maps: dict[str, dict[str, ~pathlib.Path]]

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :param candidates: All classes named ``class_name``.
    :type candidates: list[ClassInfo]

    :returns: The class, or ``None`` rather than a guess when the chain cannot be
              followed statically.
    :rtype: ClassInfo | None
    """

    if module_qualifier is None:
        local_match = next((c for c in candidates if c.file == str(path)), None)
        if local_match is not None:
            return local_match

    current_path = path
    lookup_name = class_name if module_qualifier is None else module_qualifier
    seen: set[Path] = set()

    for _ in range(6):
        if current_path in seen:
            return None
        seen.add(current_path)

        import_map = import_maps.setdefault(
            str(current_path), _build_import_resolution_map(current_path, module_index),
        )
        target_path = import_map.get(lookup_name)
        if target_path is None:
            return None

        matches = [c for c in candidates if c.file == str(target_path)]
        if matches:
            return matches[0] if len(matches) == 1 else None

        current_path = target_path
        lookup_name = class_name  # follow a re-export chain (e.g. a package __init__.py)

    return None


def collect_constructs(
    paths: list[Path], name_filter: str, registry: dict[str, list[ClassInfo]], module_index: dict[str, Path],
) -> list[ConstructSite]:
    """
    Find the calls that instantiate a class defined under the target.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :param name_filter: Regular expression on the class name; empty for all.
    :type name_filter: str

    :param registry: Class registry.
    :type registry: dict[str, list[ClassInfo]]

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :returns: The construct sites.
    :rtype: list[ConstructSite]
    """

    matcher = _make_matcher(name_filter)
    results: list[ConstructSite] = []
    import_maps: dict[str, dict[str, Path]] = {}

    for path in paths:
        tree = _parse_file(path)
        if tree is None:
            continue
        _attach_parents(tree)

        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue

            func = node.func
            if isinstance(func, ast.Name):
                class_name = func.id
                module_qualifier = None
            elif isinstance(func, ast.Attribute):
                class_name = func.attr
                module_qualifier = func.value.id if isinstance(func.value, ast.Name) else None
            else:
                continue

            if class_name not in registry or not matcher(class_name):
                continue

            candidates = registry[class_name]
            resolved = _resolve_construct_target(path, class_name, module_qualifier, import_maps, module_index, candidates)
            if resolved is not None:
                class_locations = [(resolved.file, resolved.lineno)]
            else:
                class_locations = [(candidate.file, candidate.lineno) for candidate in candidates]

            results.append(ConstructSite(class_name, str(path), node.lineno, _qualname(node), class_locations))

    return results


def print_constructs_report(construct_sites: list[ConstructSite], name_filter: str | None) -> None:
    """
    Print the constructor calls and the class each one resolves to.

    :param construct_sites: Sites from :func:`collect_constructs`.
    :type construct_sites: list[ConstructSite]

    :param name_filter: Filter used, shown when nothing was found.
    :type name_filter: str | None
    """

    if not construct_sites:
        print(f'no constructor calls found matching {name_filter!r}' if name_filter else 'no constructor calls found')
        return

    for cs in sorted(construct_sites, key=lambda c: (c.file, c.lineno)):
        print(f'{cs.file}:{cs.lineno}  in {cs.caller_qualname}  {cs.class_name}(...)')
        if len(cs.class_locations) == 1:
            loc_file, loc_lineno = cs.class_locations[0]
            print(f'    -> resolves to the class defined at {loc_file}:{loc_lineno}')
        else:
            print(f'    -> could not pin which one via import tracing; {len(cs.class_locations)} classes named {cs.class_name!r} exist:')
            for loc_file, loc_lineno in cs.class_locations:
                print(f'       {loc_file}:{loc_lineno}')

    print()


def constructs_to_json(construct_sites: list[ConstructSite]) -> list[dict]:
    """
    Convert construct sites to JSON serializable data.

    :param construct_sites: Sites from :func:`collect_constructs`.
    :type construct_sites: list[ConstructSite]

    :returns: One dict per site.
    :rtype: list[dict]
    """

    return [
        {
            'class_name': cs.class_name,
            'file': cs.file,
            'lineno': cs.lineno,
            'caller_qualname': cs.caller_qualname,
            'class_locations': [{'file': f, 'lineno': l} for f, l in cs.class_locations],
        }
        for cs in construct_sites
    ]


# ---------------------------------------------------------------------------
# --overrides: override / super-call mapping
# ---------------------------------------------------------------------------

@dataclass
class OverrideInfo:
    """
    One method that overrides an ancestor's method.

    * method_name: name of the method
    * class_name: class that overrides it
    * file: file path
    * lineno: line of the override
    * overrides: ``(class_name, file, lineno)`` of every ancestor definition
    * calls_super: the override calls the base implementation
    * super_call_line: line of that call, or ``None``
    """

    method_name: str
    class_name: str
    file: str
    lineno: int
    overrides: list[tuple[str, str, int]]
    calls_super: bool
    super_call_line: int | None


def _calls_super_method(func_node: ast.AST, method_name: str, ancestor_names: set[str]) -> int | None:
    """
    Find where a method calls its base implementation.

    Both ``super().name()`` and ``Ancestor.name()`` count.

    :param func_node: Function node of the override.
    :type func_node: ast.AST

    :param method_name: Name of the method.
    :type method_name: str

    :param ancestor_names: Names of the class's ancestors.
    :type ancestor_names: set[str]

    :returns: Line of the call, or ``None`` if there is none.
    :rtype: int | None
    """

    for node in ast.walk(func_node):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == method_name):
            continue
        value = node.func.value
        if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == 'super':
            return node.lineno
        if isinstance(value, ast.Name) and value.id in ancestor_names:
            return node.lineno
    return None


def collect_overrides(registry: dict[str, list[ClassInfo]]) -> list[OverrideInfo]:
    """
    Find every override relationship in the class registry.

    :param registry: Class registry.
    :type registry: dict[str, list[ClassInfo]]

    :returns: One entry per overriding method.
    :rtype: list[OverrideInfo]
    """

    results: list[OverrideInfo] = []

    for infos in registry.values():
        for info in infos:
            ancestors = _ancestors(info, registry)
            ancestor_names = {a.name for a in ancestors}

            for method_name, func_node in info.methods.items():
                defining_ancestors = [a for a in ancestors if method_name in a.methods]
                if not defining_ancestors:
                    continue

                super_line = _calls_super_method(func_node, method_name, ancestor_names)
                results.append(OverrideInfo(
                    method_name=method_name,
                    class_name=info.name,
                    file=info.file,
                    lineno=func_node.lineno,
                    overrides=[(a.name, a.file, a.methods[method_name].lineno) for a in defining_ancestors],
                    calls_super=super_line is not None,
                    super_call_line=super_line,
                ))

    return results


def print_override_report(overrides: list[OverrideInfo], name_filter: str | None) -> None:
    """
    Print the overrides whose class or method name matches.

    :param overrides: Overrides from :func:`collect_overrides`.
    :type overrides: list[OverrideInfo]

    :param name_filter: Regular expression, or ``None``.
    :type name_filter: str | None
    """

    if not name_filter:
        matches = overrides
    else:
        matcher = _make_matcher(name_filter)
        matches = [o for o in overrides if matcher(o.class_name) or matcher(o.method_name)]

    if not matches:
        print(f'no overrides found matching {name_filter!r}' if name_filter else 'no overrides found')
        return

    for o in sorted(matches, key=lambda o: (o.file, o.lineno)):
        print(f'{o.file}:{o.lineno}  {o.class_name}.{o.method_name}')
        for anc_name, anc_file, anc_line in o.overrides:
            print(f'    overrides {anc_name}.{o.method_name}  {anc_file}:{anc_line}')
        if o.calls_super:
            print(f'    calls super().{o.method_name}() at line {o.super_call_line} -- extends base behavior')
        else:
            print('    does NOT call super -- base implementation fully shadowed')

    print()


def overrides_to_json(overrides: list[OverrideInfo]) -> list[dict]:
    """
    Convert overrides to JSON serializable data.

    :param overrides: Overrides from :func:`collect_overrides`.
    :type overrides: list[OverrideInfo]

    :returns: One dict per override.
    :rtype: list[dict]
    """

    return [
        {
            'method_name': o.method_name,
            'class_name': o.class_name,
            'file': o.file,
            'lineno': o.lineno,
            'overrides': [
                {'class_name': n, 'file': f, 'lineno': ln} for n, f, ln in o.overrides
            ],
            'calls_super': o.calls_super,
            'super_call_line': o.super_call_line,
        }
        for o in overrides
    ]


# ---------------------------------------------------------------------------
# --imported-by: reverse import index (who imports this file)
# ---------------------------------------------------------------------------

def _module_path_for_file(path: Path) -> str:
    """
    Return the dotted module path of a file.

    :param path: File path.
    :type path: ~pathlib.Path

    :returns: Package names found through ``__init__.py`` files plus the file
              name; ``__init__`` stands for its package.
    :rtype: str
    """

    resolved = path.resolve()
    parts: list[str] = []
    if resolved.stem != '__init__':
        parts.append(resolved.stem)

    current = resolved.parent
    while (current / '__init__.py').exists():
        parts.append(current.name)
        current = current.parent

    return '.'.join(reversed(parts))


def build_module_index(paths: list[Path]) -> dict[str, Path]:
    """
    Map the dotted module path of each file to the file.

    :param paths: Files to index.
    :type paths: list[~pathlib.Path]

    :returns: Module path to file path.
    :rtype: dict[str, ~pathlib.Path]
    """

    return {_module_path_for_file(path): path for path in paths}


def _current_package(importing_path: Path, importing_module: str) -> str:
    """
    Return the package that relative imports of a module start from.

    :param importing_path: File doing the import.
    :type importing_path: ~pathlib.Path

    :param importing_module: Its dotted module path.
    :type importing_module: str

    :returns: The package path, empty for a top level module.
    :rtype: str
    """

    if importing_path.resolve().stem == '__init__':
        return importing_module
    if '.' in importing_module:
        return importing_module.rsplit('.', 1)[0]
    return ''


def _relative_anchor(current_package: str, level: int) -> str | None:
    """
    Apply the leading dots of a relative import to a package.

    :param current_package: Package of the importing module.
    :type current_package: str

    :param level: Number of leading dots.
    :type level: int

    :returns: The package the import starts from, or ``None`` if it goes above
              the top.
    :rtype: str | None
    """

    parts = current_package.split('.') if current_package else []
    cut = len(parts) - (level - 1)
    if cut < 0:
        return None
    return '.'.join(parts[:cut])


def _from_base(node: ast.ImportFrom, importing_path: Path, importing_module: str) -> str | None:
    """
    Return the absolute module path a ``from`` import takes names from.

    :param node: Import statement.
    :type node: ast.ImportFrom

    :param importing_path: File doing the import.
    :type importing_path: ~pathlib.Path

    :param importing_module: Its dotted module path.
    :type importing_module: str

    :returns: The module path, or ``None`` if a relative import cannot be
              resolved.
    :rtype: str | None
    """

    if node.level == 0:
        return node.module or ''

    anchor = _relative_anchor(_current_package(importing_path, importing_module), node.level)
    if anchor is None:
        return None
    if node.module:
        return f'{anchor}.{node.module}' if anchor else node.module
    return anchor


@dataclass
class ReverseImportEdge:
    """
    One import of a file by another.

    * importer_file: file that imports
    * lineno: line of the import
    * imported_name: name imported, ``'*'`` for a star import
    * is_type_checking: it is inside an ``if TYPE_CHECKING:`` block
    """

    importer_file: str
    lineno: int
    imported_name: str
    is_type_checking: bool


def _resolve_import(node: ast.Import, module_index: dict[str, Path]) -> list[tuple[str, Path]]:
    """
    Resolve the names of a plain ``import`` to files under the target.

    :param node: Import statement.
    :type node: ast.Import

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :returns: ``(module_name, file_path)`` pairs.
    :rtype: list[tuple[str, ~pathlib.Path]]
    """

    return [(alias.name, module_index[alias.name]) for alias in node.names if alias.name in module_index]


def _resolve_from_import(
    node: ast.ImportFrom, importing_path: Path, importing_module: str, module_index: dict[str, Path],
) -> list[tuple[str, Path]]:
    """
    Resolve the names of a ``from`` import to files under the target.

    A name that is a submodule resolves to the submodule, otherwise to the module
    it is taken from.

    :param node: Import statement.
    :type node: ast.ImportFrom

    :param importing_path: File doing the import.
    :type importing_path: ~pathlib.Path

    :param importing_module: Its dotted module path.
    :type importing_module: str

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :returns: ``(imported_name, file_path)`` pairs.
    :rtype: list[tuple[str, ~pathlib.Path]]
    """

    base = _from_base(node, importing_path, importing_module)
    if base is None:
        return []

    results: list[tuple[str, Path]] = []
    for alias in node.names:
        if alias.name == '*':
            if base in module_index:
                results.append(('*', module_index[base]))
            continue

        submodule = f'{base}.{alias.name}' if base else alias.name
        if submodule in module_index:
            results.append((alias.name, module_index[submodule]))
        elif base in module_index:
            results.append((alias.name, module_index[base]))

    return results


def collect_reverse_imports(paths: list[Path]) -> dict[str, list[ReverseImportEdge]]:
    """
    Build the graph of who imports each file.

    Only module level imports are read.

    :param paths: Files to read; only these can be targets.
    :type paths: list[~pathlib.Path]

    :returns: Imported file path to its importers.
    :rtype: dict[str, list[ReverseImportEdge]]
    """

    module_index = build_module_index(paths)
    reverse: dict[str, list[ReverseImportEdge]] = {}

    for path in paths:
        tree = _parse_file(path)
        if tree is None:
            continue
        importing_module = _module_path_for_file(path)

        for node, is_type_checking in _iter_module_level_imports(tree):
            if isinstance(node, ast.Import):
                resolved = _resolve_import(node, module_index)
            else:
                resolved = _resolve_from_import(node, path, importing_module, module_index)

            for name, target_path in resolved:
                reverse.setdefault(str(target_path), []).append(
                    ReverseImportEdge(str(path), node.lineno, name, is_type_checking)
                )

    return reverse


def _matches_file_filter(file_path: str, module_path: str, name_filter: str) -> bool:
    """
    Tell whether a file matches the ``--imported-by`` filter.

    The path as given, the path with forward slashes and the dotted module path
    are all searched.

    :param file_path: File path.
    :type file_path: str

    :param module_path: Dotted module path of the file.
    :type module_path: str

    :param name_filter: Regular expression.
    :type name_filter: str

    :returns: ``True`` if any of them matches.
    :rtype: bool
    """

    pattern = re.compile(name_filter)
    normalized_file = file_path.replace('\\', '/')
    return (
        pattern.search(file_path) is not None
        or pattern.search(normalized_file) is not None
        or pattern.search(module_path) is not None
    )


def print_reverse_report(
    reverse: dict[str, list[ReverseImportEdge]], module_index: dict[str, Path], name_filter: str | None,
) -> None:
    """
    Print each imported file with its importers.

    :param reverse: Graph from :func:`collect_reverse_imports`.
    :type reverse: dict[str, list[ReverseImportEdge]]

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :param name_filter: Regular expression on the file, or ``None``.
    :type name_filter: str | None
    """

    path_to_module = {str(path): module for module, path in module_index.items()}

    targets = sorted(reverse.keys(), key=lambda f: (path_to_module.get(f, f)))
    if name_filter:
        targets = [t for t in targets if _matches_file_filter(t, path_to_module.get(t, ''), name_filter)]

    if not targets:
        print(f'no importers found matching {name_filter!r}' if name_filter else 'no imports resolved within target')
        return

    for target in targets:
        edges = reverse[target]
        print(f'{target}  ({path_to_module.get(target, "?")})  imported by {len(edges)}x')
        for edge in sorted(edges, key=lambda e: (e.importer_file, e.lineno)):
            tag = '  [TYPE_CHECKING]' if edge.is_type_checking else ''
            print(f'  {edge.importer_file}:{edge.lineno}  imports {edge.imported_name}{tag}')
        print()


def reverse_to_json(reverse: dict[str, list[ReverseImportEdge]], module_index: dict[str, Path]) -> list[dict]:
    """
    Convert the reverse import graph to JSON serializable data.

    :param reverse: Graph from :func:`collect_reverse_imports`.
    :type reverse: dict[str, list[ReverseImportEdge]]

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :returns: One dict per imported file.
    :rtype: list[dict]
    """

    path_to_module = {str(path): module for module, path in module_index.items()}

    return [
        {
            'file': target,
            'module': path_to_module.get(target, None),
            'imported_by': [
                {
                    'importer_file': edge.importer_file,
                    'lineno': edge.lineno,
                    'imported_name': edge.imported_name,
                    'is_type_checking': edge.is_type_checking,
                }
                for edge in edges
            ],
        }
        for target, edges in reverse.items()
    ]


# ---------------------------------------------------------------------------
# mode runners -- each captures its own text report and returns it alongside
# the JSON-serializable data, so main() can run more than one mode per
# invocation and combine their output
# ---------------------------------------------------------------------------

def _capture(fn: Callable[..., None], *args: object) -> str:
    """
    Run a function and return what it prints to stdout.

    :param fn: Function to run.
    :type fn: Callable[..., None]

    :param args: Arguments passed to it.
    :type args: object

    :returns: The captured text.
    :rtype: str
    """

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn(*args)
    return buf.getvalue()


def _run_types(paths: list[Path], name_filter: str | None) -> tuple[str, list[dict]]:
    """
    Run the ``--types`` mode.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :param name_filter: Regular expression, or ``None``.
    :type name_filter: str | None

    :returns: The text report and the JSON data.
    :rtype: tuple[str, list[dict]]
    """

    all_usages: list[TypeUsage] = []
    for path in paths:
        tree = _parse_file(path)
        if tree is None:
            continue
        _attach_parents(tree)
        all_usages.extend(collect_type_usages(tree, str(path)))

    text = _capture(print_type_report, all_usages, name_filter)
    data = type_usages_to_json(all_usages, name_filter)
    return text, data


def _run_string_types(paths: list[Path], name_filter: str | None) -> tuple[str, list[dict]]:
    """
    Run the ``--string-types`` mode.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :param name_filter: Regular expression, or ``None``.
    :type name_filter: str | None

    :returns: The text report and the JSON data.
    :rtype: tuple[str, list[dict]]
    """

    all_usages: list[StringTypeUsage] = []
    for path in paths:
        tree = _parse_file(path)
        if tree is None:
            continue
        _attach_parents(tree)
        all_usages.extend(collect_string_type_usages(tree, str(path)))

    text = _capture(print_string_type_report, all_usages, name_filter)
    data = string_type_usages_to_json(all_usages, name_filter)
    return text, data


def _run_calls(paths: list[Path], name_filter: str | None, registry: dict[str, list[ClassInfo]]) -> tuple[str, list[dict]]:
    """
    Run the ``--calls`` mode.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :param name_filter: Regular expression, or ``None``.
    :type name_filter: str | None

    :param registry: Class registry.
    :type registry: dict[str, list[ClassInfo]]

    :returns: The text report and the JSON data.
    :rtype: tuple[str, list[dict]]
    """

    call_sites = collect_calls(paths, name_filter or '', registry)
    text = _capture(print_calls_report, call_sites, name_filter)
    data = calls_to_json(call_sites)
    return text, data


def _run_constructs(
    paths: list[Path], name_filter: str | None, registry: dict[str, list[ClassInfo]], module_index: dict[str, Path],
) -> tuple[str, list[dict]]:
    """
    Run the ``--constructs`` mode.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :param name_filter: Regular expression, or ``None``.
    :type name_filter: str | None

    :param registry: Class registry.
    :type registry: dict[str, list[ClassInfo]]

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :returns: The text report and the JSON data.
    :rtype: tuple[str, list[dict]]
    """

    construct_sites = collect_constructs(paths, name_filter or '', registry, module_index)
    text = _capture(print_constructs_report, construct_sites, name_filter)
    data = constructs_to_json(construct_sites)
    return text, data


def _run_overrides(registry: dict[str, list[ClassInfo]], name_filter: str | None) -> tuple[str, list[dict]]:
    """
    Run the ``--overrides`` mode.

    :param registry: Class registry.
    :type registry: dict[str, list[ClassInfo]]

    :param name_filter: Regular expression, or ``None``.
    :type name_filter: str | None

    :returns: The text report and the JSON data.
    :rtype: tuple[str, list[dict]]
    """

    overrides = collect_overrides(registry)
    text = _capture(print_override_report, overrides, name_filter)

    if name_filter:
        matcher = _make_matcher(name_filter)
        json_overrides = [o for o in overrides if matcher(o.class_name) or matcher(o.method_name)]
    else:
        json_overrides = overrides
    data = overrides_to_json(json_overrides)
    return text, data


def _run_imported_by(paths: list[Path], name_filter: str | None, module_index: dict[str, Path]) -> tuple[str, list[dict]]:
    """
    Run the ``--imported-by`` mode.

    :param paths: Files to read.
    :type paths: list[~pathlib.Path]

    :param name_filter: Regular expression on the imported file, or ``None``.
    :type name_filter: str | None

    :param module_index: Dotted module name to file path.
    :type module_index: dict[str, ~pathlib.Path]

    :returns: The text report and the JSON data.
    :rtype: tuple[str, list[dict]]
    """

    reverse = collect_reverse_imports(paths)

    if name_filter:
        path_to_module = {str(path): module for module, path in module_index.items()}
        reverse = {
            target: edges for target, edges in reverse.items()
            if _matches_file_filter(target, path_to_module.get(target, ''), name_filter)
        }

    text = _capture(print_reverse_report, reverse, module_index, name_filter)
    data = reverse_to_json(reverse, module_index)
    return text, data


def main() -> None:
    """
    Parse the command line and run the requested mode or modes.

    With no mode flag the import trace runs, or the definition lookup when
    ``--name`` is given. With several mode flags the outputs are combined, as
    labeled text sections or one JSON object keyed by mode.
    """

    parser = argparse.ArgumentParser(description='Trace import, type, call, construct, and override usage in Python source.')
    parser.add_argument('target', help='a .py file, or a directory to scan recursively')
    parser.add_argument('--depth', choices=['shallow', 'deep'], default='deep', help='import-trace detail level')

    parser.add_argument(
        '--types', action='store_true', help='switch to type-usage index mode',
    )
    parser.add_argument(
        '--string-types', action='store_true',
        help='switch to string-type mode: find every place a string literal is used as a '
             'type annotation (forward references), bare or nested in a subscript '
             '(Optional["X"], Dict[str, "X"], Union["A", "B"]), scanning the same param/'
             'return/variable annotation sites as --types',
    )
    parser.add_argument(
        '--calls', action='store_true',
        help='switch to call-site mode: find every call to a function/method, '
             'resolving self./super. receivers against the class hierarchy',
    )
    parser.add_argument(
        '--constructs', action='store_true',
        help='switch to constructor-call mode: find every call that instantiates a class '
             'defined under target (ClassName(...) or obj.ClassName(...)), distinct from '
             '--calls which cannot tell a constructor call apart from an ordinary function call',
    )
    parser.add_argument(
        '--overrides', action='store_true',
        help='switch to override-mapping mode: show override chains and whether each '
             'override calls super()',
    )
    parser.add_argument(
        '--imported-by', action='store_true',
        help='switch to reverse-import mode: for each file, list every other file under '
             'the target that imports it and at which line, resolved against the whole '
             'target tree -- point this at a directory for meaningful results',
    )
    parser.add_argument(
        '--name', default=None, metavar='PATTERN',
        help='regex pattern (matched with re.search) filtering the results of --types/'
             '--string-types/--calls/--constructs/--overrides/--imported-by (any combination of these six '
             'can be given together, sharing this one filter); omit for a full unfiltered '
             'dump. A plain '
             'literal name works fine here too -- it behaves as a substring match. If no mode '
             'flag is given at all, --name switches from the default import-trace mode to '
             'definition-lookup mode: find class/function/method definitions matching it.',
    )
    parser.add_argument(
        '--local', action='store_true',
        help='import-trace mode only: limit the report to local (in-project) imports -- '
             'relative imports and absolute imports rooted at the same top-level package as '
             'the file being scanned -- hiding stdlib/third-party imports',
    )
    parser.add_argument('--json', action='store_true', help='output JSON instead of a text report')
    args = parser.parse_args()

    target = Path(args.target)
    if target.is_dir():
        paths = sorted(target.rglob('*.py'))
    else:
        paths = [target]

    active_modes: list[str] = []
    if args.types:
        active_modes.append('types')
    if args.string_types:
        active_modes.append('string-types')
    if args.calls:
        active_modes.append('calls')
    if args.constructs:
        active_modes.append('constructs')
    if args.overrides:
        active_modes.append('overrides')
    if args.imported_by:
        active_modes.append('imported-by')

    if not active_modes:
        if args.name is not None:
            defs = collect_definitions(paths, args.name)
            if args.json:
                print(json.dumps(defs_to_json(defs), indent=2))
            else:
                print_def_report(defs, args.name)
            return

        results = [result for path in paths if (result := analyze_file(path)) is not None]

        if args.local:
            for result in results:
                pkg = result['local_package']
                result['bindings'] = {
                    name: binding for name, binding in result['bindings'].items()
                    if _is_local_module(binding.module, pkg)
                }
                result['star_imports'] = [
                    (lineno, module, is_type_checking) for lineno, module, is_type_checking in result['star_imports']
                    if _is_local_module(module, pkg)
                ]

        if args.json:
            print(json.dumps([result_to_json(result) for result in results], indent=2))
        else:
            for result in results:
                print_report(result, args.depth, args.local)
        return

    registry: dict[str, list[ClassInfo]] | None = None
    if 'calls' in active_modes or 'constructs' in active_modes or 'overrides' in active_modes:
        registry = build_class_registry(paths)

    module_index: dict[str, Path] | None = None
    if 'imported-by' in active_modes or 'constructs' in active_modes:
        module_index = build_module_index(paths)

    texts: dict[str, str] = {}
    json_results: dict[str, list[dict]] = {}

    for mode in active_modes:
        if mode == 'types':
            text, data = _run_types(paths, args.name)
        elif mode == 'string-types':
            text, data = _run_string_types(paths, args.name)
        elif mode == 'calls':
            text, data = _run_calls(paths, args.name, registry)
        elif mode == 'constructs':
            text, data = _run_constructs(paths, args.name, registry, module_index)
        elif mode == 'overrides':
            text, data = _run_overrides(registry, args.name)
        else:
            text, data = _run_imported_by(paths, args.name, module_index)
        texts[mode] = text
        json_results[mode] = data

    if len(active_modes) == 1:
        only_mode = active_modes[0]
        if args.json:
            print(json.dumps(json_results[only_mode], indent=2))
        else:
            print(texts[only_mode], end='')
        return

    if args.json:
        print(json.dumps(json_results, indent=2))
    else:
        for mode in active_modes:
            print(f'== --{mode} ==')
            print(texts[mode], end='')


if __name__ == '__main__':
    main()
