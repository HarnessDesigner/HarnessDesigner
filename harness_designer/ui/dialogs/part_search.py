# © 2025-2026 Kevin G. Schlosser

"""
The part search dialog and the query language typed into its search box.

The design rule is that what is shown is always exactly what is in the visible
search box text. There is no hidden filter: callers preload a search by writing
text into the box, and the filter-assist panels edit that same text.

The module is organized bottom-up:

1. The query language (``parse``, ``to_sql`` and
   :meth:`SearchParameters.to_text`), which needs no widgets or database
   connection apart from :func:`build_schema`.
2. Search history, saved through ``Config``.
3. Asynchronous query plumbing (:class:`QueryScope`).
4. Qt widgets: the search box, the filter-assist panels and the help dialog.
5. :class:`SearchDialog` itself, which owns all of the above.
"""

from typing import Any, TYPE_CHECKING, Union as _Union
from collections.abc import Callable, Iterator

import re
import difflib
import sqlite3
import dataclasses
import collections
from PySide6 import QtWidgets
from PySide6 import QtCore
from PySide6 import QtGui

from . import dialog_base as _dialog_base
from ..widgets import auto_complete as _auto_complete
from ... import logger as _logger
from ... import config as _config
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ... import ui as _ui
    from ...database import db_connectors as _db_connectors
    from ...database.global_db import bases as _glb_bases
    from ..editor_db import base as _editor_db_base


# =====================================================================
# 1. Query language -- pure, Qt-free, unit-testable on its own
# =====================================================================

#: The only comparison operators this grammar ever recognizes. Order
#: matters: longer operators must be checked before their single-char
#: prefixes (`>=` before `>`), which is why this is a tuple, not a set.
OPERATORS: tuple[str, ...] = ('==', '!=', '~=', '>=', '<=', '>', '<')

#: Numeric-only comparisons (meaningless against text/FK columns).
_NUMERIC_ONLY_OPERATORS = ('>=', '<=', '>', '<')

#: Internal sentinel key for the unscoped/default clause inside
#: SearchParameters.columns -- never a real field_name, so it can't
#: collide with one.
DEFAULT_KEY = '\x00default'

#: Preferred default columns a bare (unscoped) search term is checked
#: against, when present on the table -- mirrors today's part_search.py
#: behavior (part_number OR description).
_PREFERRED_DEFAULT_COLUMNS = ('part_number', 'description')

_EPSILON = 1e-9


@dataclasses.dataclass(frozen=True)
class SearchTerm:
    """
    One atomic condition.

    Exactly one of ``word``, ``phrase``, or ``operator`` with ``value`` is ever
    set.

    * word: From an unquoted run of words -- each word in the run becomes its own
            term (see ``_tokenize_value_text``), all landing in the same
            AND-group. The implicit match kind is resolved per column kind at SQL
            build time (``~=`` on free-text columns, ``==`` on FK/enum/numeric
            columns) -- see ``_term_sql``.
    * phrase: From a quoted ``"..."`` with no operator prefix -- one literal
              string, word order and adjacency preserved. Same implicit kind
              resolution as ``word``.
    * operator: One of the whitelisted operators in ``OPERATORS``, written
                directly before its value with no space between them. Always
                overrides the implicit default.
    * value: The text that follows the operator.
    """

    word: str | None = None
    phrase: str | None = None
    operator: str | None = None
    value: str | None = None


@dataclasses.dataclass
class ColumnSearch:
    """
    One column's search, a list of OR'd groups of AND'd terms.

    A comma in the text form starts a new group (OR); a run of terms separated only
    by whitespace stays in the same group (AND). Repeating a column's scope
    elsewhere in the text (the "merge rule") just appends more OR'd groups here --
    see :func:`parse`.

    * column: Field name of the column, or ``DEFAULT_KEY``.
    * groups: The OR'd groups of :class:`SearchTerm`.
    """

    column: str
    groups: list[list[SearchTerm]] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class SearchParameters:
    """
    The parsed form of a search box query string.

    It is also the transport type for a caller that wants to preload the dialog:
    :meth:`to_text` renders it back to the exact text a user could have typed, so a
    preloaded search is never a hidden side channel -- see
    :meth:`SearchDialog.__init__`.

    * columns: :class:`ColumnSearch` by column name, in the order they appear.
    """

    columns: collections.OrderedDict[str, ColumnSearch] = (  # NOQA
        dataclasses.field(default_factory=collections.OrderedDict))

    @_check_types.do
    def add(self, column: str, *terms: SearchTerm) -> None:
        """
        Add one OR-group to a column.

        A convenience for callers building parameters by hand. All of *terms* are
        AND'd together, and the group is merged with any already present for the
        column.

        :param column: Field name of the column, or ``DEFAULT_KEY``.
        :type column: str

        :param terms: The terms of the group.
        :type terms: SearchTerm
        """

        if column in self.columns:
            self.columns[column].groups.append(list(terms))
        else:
            self.columns[column] = ColumnSearch(column, [list(terms)])

    @_check_types.do
    def set_column(self, column: str, groups: list[list[SearchTerm]]) -> None:
        """
        Replace a column's whole clause.

        Unlike :meth:`add`, this does NOT merge with whatever was there before. The
        filter-assist panels use it to keep the search text in sync with their current
        state (checked items or spin box values), which is already the complete wanted
        state for that column -- merging could only ever grow a clause, never shrink it
        back down when an option got unchecked.

        :param column: Field name of the column, or ``DEFAULT_KEY``.
        :type column: str

        :param groups: The OR'd AND-groups. An empty list removes the column's clause.
        :type groups: list[list[SearchTerm]]
        """

        non_empty = [list(g) for g in groups if g]
        if non_empty:
            self.columns[column] = ColumnSearch(column, non_empty)
        else:
            self.columns.pop(column, None)

    @classmethod
    @_check_types.do
    def from_part_numbers(cls, part_numbers: list[str] | None) -> _Union["SearchParameters", None]:
        """
        Make a search for a list of part numbers.

        For the common "Add X" case: a caller has only a flat list of compatible part
        numbers (a catalog's curated compat_terminals, compat_housings and so on) and
        wants it seeded into the dialog as ``part number: "PN1","PN2"`` -- literally
        visible, editable search text.

        :param part_numbers: The part numbers.
        :type part_numbers: list[str] | None

        :returns: The parameters, or ``None`` for an empty or ``None`` list so callers
                  can pass the result straight through as ``initial_params``.
        :rtype: SearchParameters | None
        """

        if not part_numbers:
            return None

        params = cls()
        for pn in part_numbers:
            params.add('part_number', SearchTerm(phrase=pn))

        return params

    @_check_types.do
    def to_text(self, schema: "TableSchema") -> str:
        """
        Render back to the canonical search box text.

        This is what gets typed into the box for a preloaded search.

        :param schema: Schema that supplies the column labels.
        :type schema: TableSchema

        :returns: The search text.
        :rtype: str
        """

        parts = []
        for col_name, col_search in self.columns.items():
            rendered = ','.join(_render_group(g) for g in col_search.groups if g)
            if not rendered:
                continue

            if col_name == DEFAULT_KEY:
                parts.append(rendered)
            else:
                info = schema.columns.get(col_name)
                if info is not None:
                    label = info.label
                else:
                    label = col_name

                parts.append(f'{label}: {rendered}')

        return ' '.join(parts)


@_check_types.do
def _render_term(term: SearchTerm) -> str:
    """
    Render one term as search box text.

    A phrase is quoted, as is an operator value that contains white space.

    :param term: The term.
    :type term: SearchTerm

    :returns: The text.
    :rtype: str
    """

    if term.word is not None:
        return term.word

    if term.phrase is not None:
        return f'"{term.phrase}"'

    value = term.value or ''
    if any(c.isspace() for c in value):
        value = f'"{value}"'

    return f'{term.operator}{value}'


@_check_types.do
def _render_group(group: list[SearchTerm]) -> str:
    """
    Render an AND-group, its terms separated by spaces.

    :param group: The terms.
    :type group: list[SearchTerm]

    :returns: The text.
    :rtype: str
    """

    return ' '.join(_render_term(t) for t in group)


@dataclasses.dataclass(frozen=True)
class ParseProblem:
    """
    One flagged issue in a search box string.

    The message is in plain language (same voice as the help dialog), and the
    character span in the raw text is used to highlight the offending text in red
    (:meth:`SearchTextEdit.set_error_spans`) instead of just rejecting the whole
    box.

    * start: Index of the first character of the span.
    * end: Index just past the span.
    * message: What is wrong.
    """

    start: int
    end: int
    message: str


@dataclasses.dataclass
class ParseResult:
    """
    The outcome of :func:`parse`.

    * params: What was understood.
    * problems: Everything that was flagged, ordered by position.
    """

    params: SearchParameters
    problems: list[ParseProblem] = dataclasses.field(default_factory=list)


@dataclasses.dataclass(frozen=True)
class ColumnInfo:
    """
    What the search needs to know about one column.

    * field_name: Column name in the database.
    * label: Label shown to the user.
    * kind: ``'text'``, ``'fk'`` or ``'numeric'``.
    * sql_type: Declared SQL type, in upper case.
    * ref_table: Table an FK column refers to, ``None`` otherwise.
    * ref_field: Column of that table that holds the display value.
    """

    field_name: str
    label: str
    kind: str  # 'text' | 'fk' | 'numeric'
    sql_type: str
    ref_table: str | None = None
    ref_field: str | None = None


@dataclasses.dataclass
class TableSchema:
    """
    What the parser, SQL builder and UI need to know about one catalog table.

    It is resolved once, synchronously, with no queries beyond a cheap ``PRAGMA``
    call -- see :func:`build_schema`. It doubles as the identifier WHITELIST: a
    column only ever ends up in generated SQL text if it is a key of ``columns``
    here (see ``_term_sql`` and ``to_sql``) -- never a raw string taken from typed
    search text.

    * table: Table name.
    * columns: :class:`ColumnInfo` by field name.
    * label_lookup: Field name by normalized label alias.
    * default_columns: Columns an unscoped term is checked against.
    """

    table: str
    columns: dict[str, ColumnInfo] = dataclasses.field(default_factory=dict)

    # normalized alias -> field_name
    label_lookup: dict[str, str] = dataclasses.field(default_factory=dict)
    default_columns: tuple[str, ...] = ()


@_check_types.do
def _label_aliases(label: str) -> Iterator[str]:
    """
    Yield the normalized forms of a column label a user could plausibly type.

    These are the label itself in lower case with white space collapsed, and the
    same without a trailing " (unit)" parenthetical (for example "Blade Size (mm)"
    also gives "blade size").

    :param label: The column label.
    :type label: str

    :returns: A generator of the aliases.
    :rtype: Iterator[str]
    """

    base = re.sub(r'\s+', ' ', label.strip().lower())
    yield base

    stripped = re.sub(r'\s*\([^)]*\)\s*$', '', base).strip()
    if stripped and stripped != base:
        yield stripped


@_check_types.do
def build_schema(
    conn: "_db_connectors.SQLConnector",
    table_name: str,
    column_mapping: dict
) -> TableSchema:
    """
    Build the :class:`TableSchema` of a table.

    *column_mapping* is the results panel's own page class attribute that describes
    the table (for example
    ``ui.editor_db.terminal.TerminalsPage.column_mapping``): a dict keyed 0, 1, 2,
    ... in the field order that page presents, each value holding the field's
    display label and its ``field_name``, ``ref_table`` and ``ref_field``. The
    only query is one ``PRAGMA table_info`` for the real SQL types.

    Column order is *column_mapping*'s own key order, honored end to end (filter
    panel order, help dialog example selection and so on) -- not re-derived from
    anywhere else, in particular NOT ``TableBase.field_names``, which is a bare
    alphabetized list of column names with none of this information. FK information
    comes from *column_mapping* itself, not from ``PRAGMA foreign_key_list``. The
    ``id`` column and columns the table does not have are left out.

    :param conn: Database connection.
    :type conn: :class:`~harness_designer.database.db_connectors.SQLConnector`

    :param table_name: Name of the table.
    :type table_name: str

    :param column_mapping: The page class's column description.
    :type column_mapping: dict

    :returns: The schema.
    :rtype: TableSchema
    """

    conn.execute(f'PRAGMA table_info("{table_name}")')
    type_by_column = {row[1]: (row[2] or '').upper() for row in conn.fetchall()}

    columns: dict[str, ColumnInfo] = {}
    label_lookup: dict[str, str] = {}

    for idx in sorted(column_mapping.keys()):
        entry = column_mapping[idx]
        label, info = entry[0], entry[1]
        field_name = info.get('field_name', '')

        if (
            not field_name or
            field_name == 'id' or
            field_name not in type_by_column
        ):
            continue

        ref_table = info.get('ref_table')
        ref_field = info.get('ref_field')
        sql_type = type_by_column[field_name]

        if ref_table and ref_field:
            kind = 'fk'
        elif any(t in sql_type
                 for t in ('INT', 'REAL', 'FLOA', 'DOUB', 'NUMERIC')):

            kind = 'numeric'
        else:
            kind = 'text'

        columns[field_name] = ColumnInfo(
            field_name, label, kind, sql_type, ref_table, ref_field)

        for alias in _label_aliases(label):
            label_lookup.setdefault(alias, field_name)

    default_columns = tuple(c for c in _PREFERRED_DEFAULT_COLUMNS
                            if c in columns)

    return TableSchema(table_name, columns, label_lookup, default_columns)


@_check_types.do
def _trigger_pattern(schema: TableSchema) -> re.Pattern | None:
    """
    Compile the regex that finds a ``label:`` column scope in the search text.

    Labels are tried longest first so, for example, "wire awg (min)" wins over a
    shorter "wire" alias at the same position. The left boundary requires the start
    of the text or white space, so "engender:" cannot match "gender:" by mistake.

    :param schema: The table's schema.
    :type schema: TableSchema

    :returns: The pattern, or ``None`` when the table has no labelled columns.
    :rtype: re.Pattern | None
    """

    if not schema.label_lookup:
        return None

    labels = sorted(schema.label_lookup.keys(), key=len, reverse=True)
    alternation = '|'.join(re.escape(label) for label in labels)

    return re.compile(r'(?:^|(?<=\s))(' + alternation + r'):[ \t]', re.IGNORECASE)


#: A `word:` -- like shape that COULD be an attempted (but misspelled)
#: column scope, used only for the best-effort "did you mean" check.
#: Requires a letter start and 3+ chars so short/numeric left sides
#: (a ratio like "3:1") never trigger it.
_CANDIDATE_LABEL_RE = re.compile(
    r'(?:^|(?<=\s))([A-Za-z][A-Za-z0-9 ]{2,40}?):[ \t]')


@_check_types.do
def _try_float(value: str | None) -> float | None:
    """
    Convert a string to a float if possible.

    :param value: The string.
    :type value: str | None

    :returns: The number, or ``None`` when it is not one.
    :rtype: float | None
    """

    if value is None:
        return None

    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@_check_types.do
def _tokenize_value_text(
    text: str,
    base_offset: int
) -> tuple[list[list[tuple[str, int, int]]], bool]:

    """
    Split one clause's value text into OR-groups of AND'd term strings.

    Groups are separated by commas and the terms in a group by white space. A
    single left to right walk respects quoting for both separators at once, so an
    unterminated quote is found here rather than by a separate pass.

    :param text: The value text of the clause.
    :type text: str

    :param base_offset: Position of *text* in the whole search text, added to the
                        offsets.
    :type base_offset: int

    :returns: ``(groups, unterminated)``. Each term is ``(text, start, end)`` with
              offsets in the original search text.
    :rtype: tuple[list[list[tuple[str, int, int]]], bool]
    """

    groups: list[list[tuple[str, int, int]]] = [[]]
    buf_start: int | None = None
    buf_chars: list[str] = []
    in_quote = False

    @_check_types.do
    def _flush() -> None:
        """
        Add the term being collected, if any, to the current group.
        """

        nonlocal buf_start, buf_chars

        if buf_chars:
            groups[-1].append((
                ''.join(buf_chars), buf_start + base_offset,
                buf_start + len(buf_chars) + base_offset))

        buf_chars = []
        buf_start = None

    for i, ch in enumerate(text):
        if ch == '"':
            if buf_start is None:
                buf_start = i

            buf_chars.append(ch)
            in_quote = not in_quote
        elif in_quote:
            buf_chars.append(ch)
        elif ch == ',':
            _flush()
            groups.append([])
        elif ch.isspace():
            _flush()
        else:
            if buf_start is None:
                buf_start = i

            buf_chars.append(ch)

    unterminated = in_quote
    _flush()

    return [g for g in groups if g], unterminated


@_check_types.do
def _classify_term(
    term_text: str,
    start: int,
    end: int
) -> tuple[SearchTerm | None, ParseProblem | None]:

    """
    Turn one raw term string into a search term.

    :param term_text: The raw term.
    :type term_text: str

    :param start: Start of the term in the search text.
    :type start: int

    :param end: End of the term in the search text.
    :type end: int

    :returns: ``(term, None)``, or ``(None, problem)`` when the term is malformed
              (an operator with nothing after it).
    :rtype: tuple[SearchTerm | None, ParseProblem | None]
    """

    if len(term_text) >= 2 and term_text[0] == '"' and term_text[-1] == '"':
        return SearchTerm(phrase=term_text[1:-1]), None

    for op in OPERATORS:
        if term_text.startswith(op):
            raw_value = term_text[len(op):]
            if (
                len(raw_value) >= 2 and
                raw_value[0] == '"' and
                raw_value[-1] == '"'
            ):
                raw_value = raw_value[1:-1]

            if not raw_value:
                return None, ParseProblem(
                    start, end,
                    f"'{op}' needs a value right after it, e.g. '{op}2.8'.")

            return SearchTerm(operator=op, value=raw_value), None

    return SearchTerm(word=term_text), None


@_check_types.do
def _validate_term(
    term: SearchTerm,
    field_name: str,
    schema: TableSchema,
    start: int,
    end: int
) -> ParseProblem | None:

    """
    Check a term against the column it is applied to.

    Flagged are a number comparison on an unscoped term or a column that is not
    numeric, and a value or word that is not a number on a numeric column.

    :param term: The term.
    :type term: SearchTerm

    :param field_name: Column the term applies to, or ``DEFAULT_KEY``.
    :type field_name: str

    :param schema: The table's schema.
    :type schema: TableSchema

    :param start: Start of the term in the search text.
    :type start: int

    :param end: End of the term in the search text.
    :type end: int

    :returns: The problem, or ``None`` when the term is acceptable.
    :rtype: ParseProblem | None
    """

    if field_name == DEFAULT_KEY:
        if term.operator in _NUMERIC_ONLY_OPERATORS:
            return ParseProblem(
                start, end,
                f"'{term.operator}' needs a column name in front of it, "
                f"e.g. 'blade size: {term.operator}{term.value}'.")

        return None

    col = schema.columns.get(field_name)
    if col is None:
        return None

    if term.operator in _NUMERIC_ONLY_OPERATORS and col.kind != 'numeric':
        return ParseProblem(
            start, end,
            f"'{term.operator}' only makes sense on a number column -- "
            f"'{col.label}' isn't one.")

    if (
        term.operator is not None and
        col.kind == 'numeric' and
        _try_float(term.value) is None
    ):
        return ParseProblem(
            start, end,
            f"'{term.value}' isn't a number, but '{col.label}' needs one.")

    if (
        term.word is not None and
        col.kind == 'numeric' and
        _try_float(term.word) is None
    ):
        return ParseProblem(
            start, end,
            f"'{term.word}' isn't a number, but '{col.label}' needs one.")

    return None


@_check_types.do
def _flag_unmatched_labels(
    text: str,
    schema: TableSchema,
    matched_spans: list[tuple[int, int]]
) -> list[ParseProblem]:

    """
    Find likely misspelled column labels.

    A best-effort "did you mean" pass: a ``word:`` shaped span that is not a real
    column scope (so it fell through into ordinary search text) but is a close
    spelling match to a real column label was probably a typo.

    :param text: The search text.
    :type text: str

    :param schema: The table's schema.
    :type schema: TableSchema

    :param matched_spans: Spans already claimed by real column scopes, skipped.
    :type matched_spans: list[tuple[int, int]]

    :returns: One problem per suspected typo.
    :rtype: list[ParseProblem]
    """

    problems = []
    for m in _CANDIDATE_LABEL_RE.finditer(text):
        if any(s <= m.start() < e for s, e in matched_spans):
            continue

        candidate = re.sub(r'\s+', ' ', m.group(1).strip().lower())
        if candidate in schema.label_lookup:
            continue

        close = difflib.get_close_matches(
            candidate, schema.label_lookup.keys(), n=1, cutoff=0.72)

        if not close:
            continue

        real_field = schema.label_lookup[close[0]]
        real_label = schema.columns[real_field].label
        problems.append(ParseProblem(
            m.start(), m.end() - 1,
            f"There's no column called '{m.group(1).strip()}' -- did you mean '{real_label}'?"))

    return problems


@_check_types.do
def parse(text: str, schema: TableSchema) -> ParseResult:
    """
    Parse search box text against a table's schema.

    Parsing does not stop at the first problem; every one found is returned. Terms
    with a problem are left out of the result.

    :param text: The search text.
    :type text: str

    :param schema: The table's schema.
    :type schema: TableSchema

    :returns: The parameters and the problems.
    :rtype: ParseResult
    """

    problems: list[ParseProblem] = []
    columns: collections.OrderedDict[str, ColumnSearch] = collections.OrderedDict()

    pattern = _trigger_pattern(schema)
    if pattern is not None:
        triggers = list(pattern.finditer(text))
    else:
        triggers = []

    clauses: list[tuple[str, int, int]] = []
    prev_end = 0
    prev_field = DEFAULT_KEY
    for m in triggers:
        clauses.append((prev_field, prev_end, m.start()))
        prev_field = schema.label_lookup[m.group(1).lower()]
        prev_end = m.end()

    clauses.append((prev_field, prev_end, len(text)))

    for field_name, start, end in clauses:
        value_text = text[start:end]
        if not value_text.strip():
            continue

        groups_raw, unterminated = _tokenize_value_text(value_text, start)
        if unterminated:
            problems.append(ParseProblem(
                start, end, 'This has an opening " with nothing to close it.'))
            continue

        groups: list[list[SearchTerm]] = []
        for raw_group in groups_raw:
            terms: list[SearchTerm] = []
            for term_text, t_start, t_end in raw_group:
                term, problem = _classify_term(term_text, t_start, t_end)
                if problem is not None:
                    problems.append(problem)
                    continue

                validation = _validate_term(
                    term, field_name, schema, t_start, t_end)

                if validation is not None:
                    problems.append(validation)
                    continue

                terms.append(term)

            if terms:
                groups.append(terms)

        if not groups:
            continue

        if field_name in columns:
            columns[field_name].groups.extend(groups)
        else:
            columns[field_name] = ColumnSearch(field_name, groups)

    matched_spans = [(m.start(), m.end()) for m in triggers]
    problems.extend(_flag_unmatched_labels(text, schema, matched_spans))
    problems.sort(key=lambda p: p.start)

    return ParseResult(SearchParameters(columns), problems)


# ---------------------------------------------------------------------
# SQL safety: every VALUE below is passed as a bound `?` parameter,
# never string-interpolated. Every IDENTIFIER (column/table name) below
# comes only from `schema`/`col` -- never raw text. See the design
# notes' "SQL safety" section for the full rationale; do not add a
# string-built value anywhere in this file.
# ---------------------------------------------------------------------

@_check_types.do
def _escape_like(value: str) -> str:
    r"""
    Escape the backslash and the ``LIKE`` wildcards in a value.

    :param value: The value.
    :type value: str

    :returns: The escaped value, for use with ``ESCAPE '\'``.
    :rtype: str
    """

    value = value.replace('\\', '\\\\')
    value = value.replace('%', '\\%')
    value = value.replace('_', '\\_')

    return value


@_check_types.do
def _term_sql(term: SearchTerm, col: ColumnInfo) -> tuple[str, list[Any]]:
    """
    Make the SQL for one term against one real (non-default) column.

    A combination of term and column kind that means nothing (for example ``~=`` on
    a numeric column) gives an always false fragment rather than an error --
    :func:`parse` already flags the cases meant to be errors, and anything else
    reaching here is the documented "matches nothing" behaviour.

    :param term: The term.
    :type term: SearchTerm

    :param col: The column.
    :type col: ColumnInfo

    :returns: The SQL fragment and its bound parameters.
    :rtype: tuple[str, list[Any]]
    """

    operator = term.operator
    if operator is None:
        if term.phrase is not None:
            value = term.phrase
        elif term.word is not None:
            value = term.word
        else:
            return '0', []

        if col.kind != 'text':
            operator = '=='
        else:
            operator = '~='
    else:
        value = term.value or ''

    if col.kind == 'fk':
        if operator == '==':
            return (f"t.{col.field_name} IN (SELECT id FROM {col.ref_table} "
                    f"WHERE {col.ref_field} = ? COLLATE NOCASE)", [value])

        if operator == '!=':
            return (f"t.{col.field_name} NOT IN (SELECT id FROM {col.ref_table} "
                    f"WHERE {col.ref_field} = ? COLLATE NOCASE)", [value])

        if operator == '~=':
            pattern = '%' + _escape_like(value) + '%'
            return (f"t.{col.field_name} IN (SELECT id FROM {col.ref_table} "
                    f"WHERE {col.ref_field} LIKE ? ESCAPE '\\')", [pattern])

        return '0', []

    if col.kind == 'numeric':
        num = _try_float(value)
        if num is None:
            return '0', []

        is_real = any(
            t in col.sql_type for t in ('REAL', 'FLOA', 'DOUB', 'NUMERIC'))

        if operator == '==':
            if is_real:
                return f"ABS(t.{col.field_name} - ?) < {_EPSILON}", [num]

            return f"t.{col.field_name} = ?", [num]

        if operator == '!=':
            if is_real:
                return f"ABS(t.{col.field_name} - ?) >= {_EPSILON}", [num]

            return f"t.{col.field_name} != ?", [num]

        if operator == '>=':
            return f"t.{col.field_name} >= ?", [num]

        if operator == '<=':
            return f"t.{col.field_name} <= ?", [num]

        if operator == '>':
            return f"t.{col.field_name} > ?", [num]

        if operator == '<':
            return f"t.{col.field_name} < ?", [num]

        return '0', []

    # text column
    if operator == '==':
        return f"t.{col.field_name} = ? COLLATE NOCASE", [value]

    if operator == '!=':
        return f"t.{col.field_name} != ? COLLATE NOCASE", [value]

    if operator == '~=':
        return f"t.{col.field_name} LIKE ? ESCAPE '\\'", ['%' + _escape_like(value) + '%']

    return '0', []


@_check_types.do
def _default_term_sql(term: SearchTerm, schema: TableSchema) -> tuple[str, list[Any]]:
    """
    Make the SQL for one unscoped term.

    It is the same as :func:`_term_sql` but OR'd across every one of the schema's
    default columns. A term with no operator is a partial match.

    :param term: The term.
    :type term: SearchTerm

    :param schema: The table's schema.
    :type schema: TableSchema

    :returns: The SQL fragment and its bound parameters.
    :rtype: tuple[str, list[Any]]
    """

    if term.operator is not None:
        operator, value = term.operator, term.value or ''
    elif term.phrase is not None:
        operator, value = '~=', term.phrase
    elif term.word is not None:
        operator, value = '~=', term.word
    else:
        return '0', []

    clauses, params = [], []
    for field_name in schema.default_columns:
        col = schema.columns[field_name]
        frag, p = _term_sql(SearchTerm(operator=operator, value=value), col)
        clauses.append(frag)
        params.extend(p)

    if not clauses:
        return '0', []

    return '(' + ' OR '.join(clauses) + ')', params


@_check_types.do
def to_sql(params: SearchParameters, schema: TableSchema) -> tuple[str, list[Any]]:
    """
    Build the WHERE clause of a search.

    This is the only place a WHERE clause gets assembled. Each column's OR-groups
    of AND'd terms make one bound-parameter clause, and all columns are AND'd
    together. Columns that are not in the schema are ignored.

    :param params: The parsed search.
    :type params: SearchParameters

    :param schema: The table's schema.
    :type schema: TableSchema

    :returns: The clause without the ``WHERE`` keyword, using the table alias
              ``t``, and its parameters. Both are empty when there is nothing to
              filter on.
    :rtype: tuple[str, list[Any]]
    """

    column_clauses = []
    sql_params: list[Any] = []

    for col_name, col_search in params.columns.items():
        group_clauses = []
        for group in col_search.groups:
            term_clauses = []
            for term in group:
                if col_name == DEFAULT_KEY:
                    frag, p = _default_term_sql(term, schema)
                else:
                    col = schema.columns.get(col_name)
                    if col is None:
                        continue

                    frag, p = _term_sql(term, col)
                term_clauses.append(frag)
                sql_params.extend(p)

            if term_clauses:
                group_clauses.append('(' + ' AND '.join(term_clauses) + ')')

        if group_clauses:
            column_clauses.append('(' + ' OR '.join(group_clauses) + ')')

    if not column_clauses:
        return '', []

    return ' AND '.join(column_clauses), sql_params


@_check_types.do
def without_column(params: SearchParameters, column: str) -> SearchParameters:
    """
    Copy search parameters with one column removed.

    Used by the zero result diagnostic to test whether dropping that column would
    produce any results.

    :param params: The parameters to copy.
    :type params: SearchParameters

    :param column: Column to leave out.
    :type column: str

    :returns: The new parameters.
    :rtype: SearchParameters
    """

    remaining = collections.OrderedDict(
        (k, v) for k, v in params.columns.items() if k != column)

    return SearchParameters(remaining)


@_check_types.do
def _searched_part_number(params: SearchParameters) -> str:
    """
    Get the one part number a search is looking for.

    The search counts as a part number search when it has a single term in the part
    number column, or a single unscoped term, that is at least 4 characters long,
    has a digit in it and no space.

    :param params: The parsed search.
    :type params: SearchParameters

    :returns: The part number, or ``''`` when it is not a part number search.
    :rtype: str
    """

    search = params.columns.get('part_number')

    if search is None:
        search = params.columns.get(DEFAULT_KEY)

    if search is None or len(search.groups) != 1 or len(search.groups[0]) != 1:
        return ''

    term = search.groups[0][0]

    if term.operator is None:
        value = term.phrase or term.word or ''
    elif term.operator in ('==', '~='):
        value = term.value or ''
    else:
        value = ''

    value = value.strip()

    if len(value) < 4 or ' ' in value or not any(c.isdigit() for c in value):
        return ''

    return value


# =====================================================================
# 2. Search history -- Config-backed, MRU, capped at 50, per table
# =====================================================================

_HISTORY_CAP = 50


@_check_types.do
def get_search_history(table: str) -> list[str]:
    """
    Get the saved searches of a table.

    :param table: Table name.
    :type table: str

    :returns: The search texts, oldest first.
    :rtype: list[str]
    """

    history = dict(_config.Config.part_search.history or {})

    return list(history.get(table, []))


@_check_types.do
def record_search(table: str, text: str) -> None:
    """
    Record a successfully run search in the history.

    It is moved to the end if it already exists (no duplicates, most recent last),
    the history is capped at ``_HISTORY_CAP`` entries, and it is saved with the
    ``Config`` system, so it survives closing this dialog and restarting the app --
    see ``Config.part_search`` in ``config.py``. Blank text is ignored.

    :param table: Table name.
    :type table: str

    :param text: The search text.
    :type text: str
    """

    text = text.strip()
    if not text:
        return

    history = dict(_config.Config.part_search.history or {})
    entries = list(history.get(table, []))

    if text in entries:
        entries.remove(text)

    entries.append(text)

    if len(entries) > _HISTORY_CAP:
        entries = entries[-_HISTORY_CAP:]

    history[table] = entries
    _config.Config.part_search.history = history


# =====================================================================
# 3. Async query plumbing
# =====================================================================

class _QueryWorker(QtCore.QObject):
    """
    Runs SQL on a worker thread with its own SQLite connection.
    """

    # request_id, rows, error
    resultReady: QtCore.SignalInstance = QtCore.Signal(int, object, object)

    @_check_types.do
    def __init__(self, db_path: str):
        """
        Remember which database to open.

        :param db_path: Path of the SQLite database.
        :type db_path: str
        """

        super().__init__()
        self._db_path = db_path
        self._conn: sqlite3.Connection | None = None

    @QtCore.Slot()
    @_check_types.do
    def open(self) -> None:
        """
        Open the connection, run when the worker thread starts.
        """

        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)

    @QtCore.Slot(int, str, list)
    @_check_types.do
    def run_query(self, request_id: int, sql: str, params: list) -> None:
        """
        Run a query and emit ``resultReady``.

        The signal carries the rows, or ``None`` and the exception.

        :param request_id: Number that identifies the request.
        :type request_id: int

        :param sql: The query.
        :type sql: str

        :param params: Bound parameters.
        :type params: list
        """

        try:
            cur = self._conn.cursor()
            cur.execute(sql, params)
            rows = cur.fetchall()
            cur.close()
            self.resultReady.emit(request_id, rows, None)
        except Exception as exc:  # NOQA
            self.resultReady.emit(request_id, None, exc)


class QueryScope(QtCore.QObject):
    """
    A reusable "run in the background, drop the result if stale" helper.

    It owns one worker thread for the whole lifetime of the dialog.
    :meth:`new_generation` marks every earlier, still running request as stale
    without needing to cancel it.
    """

    _queryRequested: QtCore.SignalInstance = QtCore.Signal(int, str, list)

    @_check_types.do
    def __init__(self, db_path: str, parent: QtCore.QObject | None = None):
        """
        Start the worker thread.

        :param db_path: Path of the SQLite database.
        :type db_path: str

        :param parent: Owning Qt object.
        :type parent: QtCore.QObject | None
        """

        super().__init__(parent)
        self._next_id = 0
        self._pending: dict[int, tuple[int, Callable]] = {}
        self._gen = 0

        self._thread = QtCore.QThread(parent)
        self._worker = _QueryWorker(db_path)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.open)  # NOQA
        self._queryRequested.connect(self._worker.run_query)  # NOQA
        self._worker.resultReady.connect(self._on_result)
        self._thread.start()

    @_check_types.do
    def new_generation(self) -> None:
        """
        Start a new generation.

        Results of any request issued before this call are dropped when they arrive.
        """

        self._gen += 1
        self._pending.clear()

    @_check_types.do
    def run(self, sql: str, params: list, callback: Callable) -> None:
        """
        Run a query on the worker thread.

        :param sql: The query.
        :type sql: str

        :param params: Bound parameters.
        :type params: list

        :param callback: Called on the owning thread with the list of rows.
        :type callback: Callable
        """

        self._next_id += 1
        request_id = self._next_id
        self._pending[request_id] = (self._gen, callback)
        self._queryRequested.emit(request_id, sql, list(params))

    @_check_types.do
    def _on_result(self, request_id: int,
                   rows: list | None, error: Exception | None) -> None:
        """
        Pass a result to its callback unless the request is stale.

        A failed query is logged and the callback gets an empty list.

        :param request_id: Number of the request.
        :type request_id: int

        :param rows: Rows of the result, ``None`` on an error.
        :type rows: list | None

        :param error: The exception, ``None`` on success.
        :type error: Exception | None
        """

        entry = self._pending.pop(request_id, None)
        if entry is None:
            return

        gen, callback = entry
        if gen != self._gen:
            return

        if error is not None:
            _logger.error('Search dialog query failed:', error)
            callback([])
            return

        callback(rows)

    @_check_types.do
    def shutdown(self) -> None:
        """
        Stop the worker thread and wait for it to finish.
        """

        self._thread.quit()
        self._thread.wait()


# =====================================================================
# 4a. Search box widget -- red-span highlighting + contextual autocomplete
#     + keyboard-driven history (Down steps through it, Up opens a full
#     scrollable dropdown -- replaces the earlier "History" toolbutton)
# =====================================================================

class _HistoryPopup(QtWidgets.QFrame):
    """
    Scrollable dropdown of the past searches of one table.

    It is opened by pressing Up in the search box. It is a real
    ``Qt.WindowType.Popup`` top level widget (the window type ``QComboBox``'s own
    dropdown uses) placed directly below the search box with the same width. Arrow
    keys move the current row, Enter or a click selects it, and Escape (or losing
    focus, automatic for a popup) closes without selecting.

    Signals:

    * entrySelected: Text of the chosen entry.
    """

    entrySelected: QtCore.SignalInstance = QtCore.Signal(str)

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget):
        """
        Build the popup's list.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget
        """

        super().__init__(parent, QtCore.Qt.WindowType.Popup)
        self.setFrameShape(QtWidgets.QFrame.Shape.StyledPanel)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 1)

        self.list = QtWidgets.QListWidget(self)
        self.list.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.list.itemClicked.connect(self._on_item_clicked)
        lay.addWidget(self.list)

    @_check_types.do
    def show_for(self, entries: list[str], anchor: QtWidgets.QWidget) -> None:
        """
        Fill the list and show it below a widget, matching its width.

        At most 10 rows are visible at once.

        :param entries: The searches, most recent first.
        :type entries: list[str]

        :param anchor: Widget to show below.
        :type anchor: QtWidgets.QWidget
        """

        self.list.clear()
        self.list.addItems(entries)

        self.setFixedWidth(anchor.width())

        if self.list.count():
            row_height = self.list.sizeHintForRow(0)
        else:
            row_height = 20

        max_visible_rows = 10
        visible_rows = min(self.list.count(), max_visible_rows)
        self.setFixedHeight(visible_rows * row_height + 8)

        pos = anchor.mapToGlobal(QtCore.QPoint(0, anchor.height()))
        self.move(pos)

        if self.list.count():
            self.list.setCurrentRow(0)

        self.show()
        self.setFocus()

    @_check_types.do
    def _on_item_clicked(self, item: QtWidgets.QListWidgetItem) -> None:
        """
        Select the clicked entry and close.

        :param item: The clicked item.
        :type item: QtWidgets.QListWidgetItem
        """

        self.entrySelected.emit(item.text())
        self.close()

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        Move through the list, select with Enter or close with Escape.

        :param event: The key event.
        :type event: QtGui.QKeyEvent
        """

        if event.key() == QtCore.Qt.Key.Key_Up:
            row = max(0, self.list.currentRow() - 1)
            self.list.setCurrentRow(row)

            return

        if event.key() == QtCore.Qt.Key.Key_Down:
            row = min(self.list.count() - 1, self.list.currentRow() + 1)
            self.list.setCurrentRow(row)

            return

        if event.key() in (QtCore.Qt.Key.Key_Enter, QtCore.Qt.Key.Key_Return):
            item = self.list.currentItem()
            if item is not None:
                self.entrySelected.emit(item.text())

            self.close()

            return

        if event.key() == QtCore.Qt.Key.Key_Escape:
            self.close()
            return

        super().keyPressEvent(event)


class SearchTextEdit(QtWidgets.QPlainTextEdit):
    """
    The single line search box.

    A plain ``QLineEdit`` cannot color a span of its own text, which highlighting a
    problem in red needs, so this is a height locked ``QPlainTextEdit`` that uses
    ``ExtraSelection`` instead. It also provides contextual autocompletion (column
    labels at the start of a clause, that column's known values right after its
    ``label:``), built on the ``_AutoCompleter`` choice class from
    ``ui/widgets/auto_complete.py`` -- that control's own ``setCompleter()`` is for
    QLineEdit and QComboBox only, so the popup wiring here is separate.

    Signals:

    * searchRequested: Enter was pressed.
    """

    searchRequested: QtCore.SignalInstance = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget,
                 schema: TableSchema, table_name: str):
        """
        Set up the box, its completer and the duplicate column check.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget

        :param schema: Schema of the searched table.
        :type schema: TableSchema

        :param table_name: Table name, used for the search history.
        :type table_name: str
        """

        self._init = 2

        super().__init__(parent)
        self._schema = schema
        self._table_name = table_name
        self._fk_choices = _auto_complete._AutoCompleter([])  # NOQA

        self._label_choices = _auto_complete._AutoCompleter(  # NOQA
            [f'{c.label}: ' for c in schema.columns.values()])

        self._fk_values: dict[str, list[str]] = {}

        #: None = not currently stepping through history via Down;
        #: otherwise an index into get_search_history()'s own (oldest-
        #: first) list -- see _recall_history_step.
        self._history_index: int | None = None
        self._history_popup: _HistoryPopup | None = None

        self.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)

        self.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.setVerticalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.setTabChangesFocus(True)

        #: QPlainTextEdit's own sizeHint()/minimumSizeHint() are static
        #: (a generic 256x192 / 76x76 in this build, confirmed
        #: 2026-09-04) -- neither one accounts for NoWrap's horizontal
        #: scrollbar appearing/disappearing, so the box has to be told
        #: explicitly. The font's own metrics already bake in its
        #: natural top/bottom spacing, so fontMetrics().height() alone
        #: is the control's one-line height -- no separate margin/frame
        #: padding added on top. setFixedHeight() below locks the
        #: widget to exactly this, and _update_height()/eventFilter
        #: grow it by the scrollbar's own height only while that
        #: scrollbar is actually visible, so the text is never squeezed
        #: out of its own viewport by a scrollbar with nowhere to fit
        #: (confirmed reproduction of that exact failure mode
        #: 2026-09-04).
        metrics = self.fontMetrics()
        base_height = metrics.height()

        self.setFixedHeight(base_height + 14)
        self.horizontalScrollBar().installEventFilter(self)

        self._completer = QtWidgets.QCompleter(self)
        self._completer.setWidget(self)

        self._completer.setCaseSensitivity(
            QtCore.Qt.CaseSensitivity.CaseInsensitive)

        self._completer.setCompletionMode(
            QtWidgets.QCompleter.CompletionMode.PopupCompletion)

        self._completer.activated.connect(self._insert_completion)

        #: True while the same column label appears more than once in
        #: the box's own text (e.g. two separate "Gender: " clauses) --
        #: gates keyPressEvent/insertFromMimeData below so no further
        #: text can be typed or pasted in until the duplicate is
        #: resolved, rather than letting it silently pile up. Kept
        #: separate from _problem_selections (do_search's own parse-
        #: error highlighting) so the two features never clobber each
        #: other's ExtraSelections -- _apply_highlights() combines both.
        self._has_duplicate_columns = False
        self._problem_selections: list[QtWidgets.QTextEdit.ExtraSelection] = []
        self._duplicate_selections: list[QtWidgets.QTextEdit.ExtraSelection] = []
        self.textChanged.connect(self._check_duplicate_columns)  # NOQA

    @_check_types.do
    def eventFilter(self, obj: QtCore.QObject, event: QtCore.QEvent) -> bool:
        """
        Grow the box while its horizontal scroll bar is visible.

        The first two show or hide events are ignored.

        :param obj: The watched object.
        :type obj: QtCore.QObject

        :param event: The event.
        :type event: QtCore.QEvent

        :returns: The base class result.
        :rtype: bool
        """

        if (
            obj is self.horizontalScrollBar() and
            event.type() in (QtCore.QEvent.Type.Show, QtCore.QEvent.Type.Hide)
        ):
            if self._init:
                self._init -= 1
            else:
                metrics = self.fontMetrics()
                base_height = metrics.height()

                if self.horizontalScrollBar().isVisible():
                    self.setFixedHeight(
                        base_height + self.horizontalScrollBar().size().height() + 18)
                else:
                    self.setFixedHeight(base_height + 14)

        return super().eventFilter(obj, event)

    @_check_types.do
    def set_fk_values(self, field_name: str, values: list[str]) -> None:
        """
        Set the values offered for completion after a column's label.

        :param field_name: The column.
        :type field_name: str

        :param values: Its known values.
        :type values: list[str]
        """

        self._fk_values[field_name] = list(values)

    @_check_types.do
    def _handle_quote_key(self, event: QtGui.QKeyEvent) -> bool:
        """
        Pair up typed double quotes.

        Opening a quote inserts its closing mate and leaves the cursor between them;
        typing ``"`` again in front of that mate just steps over it. Whether a press
        opens or closes is decided by the parity of the number of quotes from the start
        of the text to the cursor -- even means nothing is open, odd means one is.

        :param event: The key event.
        :type event: QtGui.QKeyEvent

        :returns: ``True`` when the key was fully handled and the normal insert must
                  not happen.
        :rtype: bool
        """

        cursor = self.textCursor()
        if cursor.hasSelection():
            return False

        text = self.toPlainText()
        pos = cursor.position()
        quotes_before = text[:pos].count('"')
        next_char = text[pos] if pos < len(text) else ''

        if next_char == '"':
            if quotes_before % 2 == 1:
                event.accept()
                cursor.setPosition(pos + 1)
                self.setTextCursor(cursor)
                return True

            return False

        if next_char == '' or next_char.isspace():
            if quotes_before % 2 == 0:
                event.accept()
                cursor.insertText('""')
                cursor.setPosition(pos + 1)
                self.setTextCursor(cursor)
                return True

            return False

        return False

    @_check_types.do
    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        """
        Handle search, history, quoting and completion keys.

        Down steps back through the history and Up opens it, unless the completer popup
        is showing. Enter requests a search. While a column label is duplicated, keys
        that would insert text are ignored.

        :param event: The key event.
        :type event: QtGui.QKeyEvent
        """

        if (
            self._completer.popup().isVisible() and
            event.key() in (QtCore.Qt.Key.Key_Enter, QtCore.Qt.Key.Key_Return,
                            QtCore.Qt.Key.Key_Escape, QtCore.Qt.Key.Key_Tab)
        ):
            event.ignore()
            return

        completer_visible = self._completer.popup().isVisible()

        if event.key() == QtCore.Qt.Key.Key_Down and not completer_visible:
            self._recall_history_step()
            return

        if event.key() == QtCore.Qt.Key.Key_Up and not completer_visible:
            self._show_history_popup()
            return

        # Any other key breaks a Down-recall walk in progress -- the
        # next Down press starts fresh from the most recent entry.
        self._history_index = None

        if event.key() in (QtCore.Qt.Key.Key_Enter, QtCore.Qt.Key.Key_Return):
            self.searchRequested.emit()
            return

        # A duplicated column label is flagged red/green by
        # _check_duplicate_columns -- block anything that would insert
        # more text (typing, paste) until it's resolved, while still
        # allowing Backspace/Delete/navigation/selection so the user
        # can actually fix it. event.text() is empty for those (and for
        # Escape/Tab, already handled above), so this only catches
        # genuine character insertion and the Paste shortcut.
        if self._has_duplicate_columns and (
            event.text() or event.matches(QtGui.QKeySequence.StandardKey.Paste)
        ):
            event.ignore()
            return

        if event.text() == '"' and self._handle_quote_key(event):
            self._update_completer()
            return

        super().keyPressEvent(event)
        self._update_completer()

    @_check_types.do
    def insertFromMimeData(self, source: QtCore.QMimeData) -> None:
        """
        Paste or drop text, unless a column label is duplicated.

        This covers the paths that bypass :meth:`keyPressEvent`, such as context menu
        Paste and drag and drop.

        :param source: The data being inserted.
        :type source: QtCore.QMimeData
        """

        #: Covers paste/drop paths that bypass keyPressEvent entirely
        #: (context-menu Paste, drag-and-drop) -- same duplicate-column
        #: gate as above.
        if self._has_duplicate_columns:
            return

        super().insertFromMimeData(source)

    @_check_types.do
    def _set_text_and_move_to_end(self, text: str) -> None:
        """
        Replace the text and put the cursor at its end.

        :param text: The new text.
        :type text: str
        """

        self.setPlainText(text)
        cursor = self.textCursor()
        cursor.movePosition(QtGui.QTextCursor.MoveOperation.End)
        self.setTextCursor(cursor)

    @_check_types.do
    def _recall_history_step(self) -> None:
        """
        Recall the next older search, for the Down key.

        The first press recalls the most recent search and each further press the one
        before it, stopping at the oldest. Any other key restarts the walk.
        """

        entries = get_search_history(self._table_name)  # oldest-first
        if not entries:
            return

        if self._history_index is None:
            self._history_index = len(entries) - 1
        else:
            self._history_index = max(0, self._history_index - 1)

        self._set_text_and_move_to_end(entries[self._history_index])

    @_check_types.do
    def _show_history_popup(self) -> None:
        """
        Open the whole history as a dropdown, most recent first, for the Up key.
        """

        entries = list(reversed(get_search_history(self._table_name)))
        if not entries:
            return

        if self._history_popup is None:
            self._history_popup = _HistoryPopup(self)
            self._history_popup.entrySelected.connect(self._on_history_selected)

        self._history_popup.show_for(entries, self)

    @_check_types.do
    def _on_history_selected(self, text: str) -> None:
        """
        Put a search chosen from the history into the box.

        :param text: The search text.
        :type text: str
        """

        self._set_text_and_move_to_end(text)
        self._history_index = None
        self.setFocus()

    @_check_types.do
    def _current_fragment(self) -> tuple[int, int, str]:
        """
        Find the word being typed at the cursor.

        :returns: Its start, the cursor position and the text between them.
        :rtype: tuple[int, int, str]
        """

        pos = self.textCursor().position()
        text = self.toPlainText()
        start = pos
        while start > 0 and text[start - 1] not in ' \t,\n':
            start -= 1

        return start, pos, text[start:pos]

    @_check_types.do
    def _update_completer(self) -> None:
        """
        Show or hide the completion popup for the word at the cursor.

        Right after a column scope the column's known values are offered; where a
        clause can start, the column labels are.
        """

        start, pos, fragment = self._current_fragment()
        if not fragment:
            self._completer.popup().hide()

            return

        text = self.toPlainText()
        prefix_text = text[:start]
        scope_match = re.search(
            r'([A-Za-z][A-Za-z0-9 ]*?):[ \t]*$', prefix_text)

        if scope_match:
            field_name = self._schema.label_lookup.get(
                scope_match.group(1).strip().lower())

            if field_name:
                choices = self._fk_values.get(field_name, [])
            else:
                choices = []
        else:
            boundary = max(prefix_text.rfind(','),
                           prefix_text.rfind('\n'),
                           prefix_text.rfind(' '))

            # column labels are only offered at the true start of a clause
            if boundary < 0 or prefix_text[:boundary + 1].strip() == '':
                choices = self._label_choices.GetChoices()
            else:
                choices = []

        if not choices:
            self._completer.popup().hide()
            return

        self._completer.setModel(QtCore.QStringListModel(choices, self._completer))
        self._completer.setCompletionPrefix(fragment)

        rect = self.cursorRect()
        rect.setWidth(self._completer.popup().sizeHintForColumn(0) + 24)
        self._completer.complete(rect)

    @_check_types.do
    def _insert_completion(self, text: str) -> None:
        """
        Replace the word at the cursor with the chosen completion.

        :param text: The completion.
        :type text: str
        """

        start, pos, _fragment = self._current_fragment()
        cursor = self.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(pos, QtGui.QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(text)
        self.setTextCursor(cursor)

    @_check_types.do
    def set_error_spans(self, spans: list[tuple[int, int]]) -> None:
        """
        Mark spans of the text in red.

        ``ExtraSelection`` colors text without altering it, the technique code editors
        use for spell check underlines. These are kept apart from the duplicate column
        marks, so neither one wipes out the other.

        :param spans: ``(start, end)`` positions, end not included. An empty list
                      clears the marks.
        :type spans: list[tuple[int, int]]
        """

        selections = []
        doc = self.document()
        for start, end in spans:
            sel = QtWidgets.QTextEdit.ExtraSelection()
            cursor = QtGui.QTextCursor(doc)
            cursor.setPosition(max(0, start))

            cursor.setPosition(
                max(start + 1, end), QtGui.QTextCursor.MoveMode.KeepAnchor)

            sel.cursor = cursor
            fmt = QtGui.QTextCharFormat()
            fmt.setForeground(QtGui.QColor('red'))

            fmt.setUnderlineStyle(
                QtGui.QTextCharFormat.UnderlineStyle.SpellCheckUnderline)

            fmt.setUnderlineColor(QtGui.QColor('red'))
            sel.format = fmt
            selections.append(sel)

        self._problem_selections = selections
        self._apply_highlights()

    @_check_types.do
    def _apply_highlights(self) -> None:
        """
        Show both the problem marks and the duplicate column marks.
        """

        self.setExtraSelections(self._problem_selections + self._duplicate_selections)

    @_check_types.do
    def _colored_span(
        self, start: int, end: int, color: QtGui.QColor
    ) -> QtWidgets.QTextEdit.ExtraSelection:
        """
        Make a selection that colors a span of the text.

        :param start: Start of the span.
        :type start: int

        :param end: End of the span.
        :type end: int

        :param color: Text color.
        :type color: QtGui.QColor

        :returns: The selection.
        :rtype: QtWidgets.QTextEdit.ExtraSelection
        """

        sel = QtWidgets.QTextEdit.ExtraSelection()
        cursor = QtGui.QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QtGui.QTextCursor.MoveMode.KeepAnchor)
        sel.cursor = cursor
        fmt = QtGui.QTextCharFormat()
        fmt.setForeground(color)
        sel.format = fmt
        return sel

    @_check_types.do
    def _check_duplicate_columns(self) -> None:
        """
        Flag column labels that appear more than once.

        Only the ``label:`` trigger is colored, not the whole clause: the first
        occurrence green and the later ones red. Until it is resolved, typing and
        pasting are refused. It runs on every text change, so it follows typing, undo,
        redo and history recall alike. Filter panel clicks replace a single clause
        (:meth:`apply_column_terms`), so they cannot create a duplicate.
        """

        text = self.toPlainText()
        pattern = _trigger_pattern(self._schema)

        by_field: dict[str, list[tuple[int, int]]] = {}
        if pattern is not None:
            for m in pattern.finditer(text):
                field_name = self._schema.label_lookup[m.group(1).lower()]
                by_field.setdefault(field_name, []).append((m.start(), m.end()))

        selections = []
        has_duplicate = False
        for spans in by_field.values():
            if len(spans) < 2:
                continue

            has_duplicate = True
            selections.append(self._colored_span(*spans[0], QtGui.QColor('green')))
            for start, end in spans[1:]:
                selections.append(self._colored_span(start, end, QtGui.QColor('red')))

        self._has_duplicate_columns = has_duplicate
        self._duplicate_selections = selections
        self._apply_highlights()

    @_check_types.do
    def _clause_spans(self) -> list[tuple[str, int, int]]:
        """
        Get the span of every clause in the current text.

        For a real column the span covers the whole clause including its ``label:``
        trigger, so a caller can replace or remove it as one unit.

        :returns: ``(field_name_or_DEFAULT_KEY, start, end)`` for each clause.
        :rtype: list[tuple[str, int, int]]
        """

        text = self.toPlainText()
        pattern = _trigger_pattern(self._schema)
        if pattern is not None:
            triggers = list(pattern.finditer(text))
        else:
            triggers = []

        spans = []
        prev_start = 0
        prev_field = DEFAULT_KEY

        for m in triggers:
            spans.append((prev_field, prev_start, m.start()))
            prev_field = self._schema.label_lookup[m.group(1).lower()]
            prev_start = m.start()

        spans.append((prev_field, prev_start, len(text)))

        return spans

    @_check_types.do
    def apply_column_terms(self, column: str,
                           groups: list[list[SearchTerm]]) -> None:
        """
        Replace a column's whole clause in the search text.

        *groups* is the complete wanted state (for example one group per checked value,
        or the single AND-group of a range panel's Min and Max). It is never appended
        to what was there, since that could only ever grow a clause (unchecking an
        item, or applying a range again with new bounds, could not remove the old
        text).

        Only that column's clause is rewritten, with a cursor edit rather than
        ``setPlainText()``, so the box's undo stack gets one step per call, the same as
        if the user had typed over the selection.

        :param column: Field name of the column, or ``DEFAULT_KEY``.
        :type column: str

        :param groups: The OR'd AND-groups, empty to remove the clause.
        :type groups: list[list[SearchTerm]]
        """

        text = self.toPlainText()
        result = parse(text, self._schema)
        result.params.set_column(column, groups)

        col_search = result.params.columns.get(column)
        if col_search is not None:
            rendered_groups = ','.join(
                _render_group(g) for g in col_search.groups if g)

        else:
            rendered_groups = ''

        if column == DEFAULT_KEY:
            new_clause_text = rendered_groups
        elif rendered_groups:
            label = self._schema.columns[column].label
            new_clause_text = f'{label}: {rendered_groups}'
        else:
            new_clause_text = ''

        span = None
        for field_name, start, end in self._clause_spans():
            if field_name == column:
                span = (start, end)
                break

        cursor = self.textCursor()
        if span is not None:
            cursor.setPosition(span[0])
            cursor.setPosition(span[1], QtGui.QTextCursor.MoveMode.KeepAnchor)

            if new_clause_text:
                cursor.insertText(new_clause_text.strip() + ' ')
            else:
                cursor.insertText('')

        elif new_clause_text:
            cursor.movePosition(QtGui.QTextCursor.MoveOperation.End)

            if text and not text[-1].isspace():
                cursor.insertText(' ')

            cursor.insertText(new_clause_text.strip() + ' ')

        self.setTextCursor(cursor)
        self.setFocus()


# =====================================================================
# 4b. Filter-assist panels -- write INTO the search text, hold no state
# =====================================================================

PANEL_W = 190
PANEL_H = 220

#: Extra height the filter STRIP's own QScrollArea needs beyond a
#: single panel's minimum height -- its frame border plus the
#: horizontal scrollbar (ScrollBarAsNeeded, and it typically IS shown
#: since panels run side by side) both eat into the vertical viewport,
#: on top of PANEL_H. Deliberately a SEPARATE constant from PANEL_H,
#: not derived from it -- both filter_scroll's fixed height and each
#: panel's own minimum height used to come from PANEL_H together, so
#: raising PANEL_H moved the ceiling and the content needing to fit
#: under it by the same amount and never actually closed the gap
#: (confirmed 2026-09-03 -- changing PANEL_H alone had zero visible
#: effect on where the Reset button got clipped). This is the number
#: that actually controls that slack.
_FILTER_SCROLL_EXTRA = 40


class _FilterPanelBase(QtWidgets.QWidget):
    """
    Base class of the filter-assist panels.

    A panel is purely an input ASSIST for the search text -- it has no filter state
    of its own and no SQL path of its own. Using it edits the search box text with
    :meth:`SearchTextEdit.apply_column_terms`, and what it displays is always
    derived again from the parsed text (:meth:`sync_from_text`).

    * search_edit: The search box the panel writes into.
    * col: The column the panel is for.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget,
                 search_edit: SearchTextEdit, col: ColumnInfo):
        """
        Store the search box and column and size the panel.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget

        :param search_edit: The search box.
        :type search_edit: SearchTextEdit

        :param col: The column.
        :type col: ColumnInfo
        """

        super().__init__(parent)
        self.search_edit = search_edit
        self.col = col
        self.setMinimumSize(PANEL_W, PANEL_H)
        self.setMaximumWidth(PANEL_W)

    @_check_types.do
    def sync_from_text(self) -> None:
        """
        Set the panel's controls from the search text, to be overridden.

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError

    @_check_types.do
    def clear(self) -> None:
        """
        Remove the column's clause, to be overridden.

        :raises NotImplementedError: Always, in the base class.
        """

        raise NotImplementedError


class FKFilterPanel(_FilterPanelBase):
    """
    Checklist of the known values of an FK column.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget,
                 search_edit: SearchTextEdit,
                 col: ColumnInfo, values: list[str]):
        """
        Build the checklist and Reset button.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget

        :param search_edit: The search box.
        :type search_edit: SearchTextEdit

        :param col: The column.
        :type col: ColumnInfo

        :param values: The column's values.
        :type values: list[str]
        """

        super().__init__(parent, search_edit, col)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(f'<b>{col.label}</b>', self))

        self.list = QtWidgets.QListWidget(self)

        for v in values:
            item = QtWidgets.QListWidgetItem(str(v))
            item.setFlags(item.flags() | QtCore.Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.CheckState.Unchecked)
            self.list.addItem(item)

        lay.addWidget(self.list, 1)

        reset = QtWidgets.QPushButton('Reset', self)
        reset.clicked.connect(self.clear)
        lay.addWidget(reset)

        self.list.itemClicked.connect(self._on_click)

    @_check_types.do
    def _on_click(self, _: QtWidgets.QListWidgetItem) -> None:
        """
        Write the whole checked selection into the search text.

        Every checked item is sent, not just the one toggled, so the clause always
        reflects exactly what is checked. This is what lets
        :meth:`SearchTextEdit.apply_column_terms` drop a value when it is unchecked.

        :param _: The clicked item, not used.
        :type _: QtWidgets.QListWidgetItem
        """

        groups = []
        for i in range(self.list.count()):
            it = self.list.item(i)

            if it.checkState() == QtCore.Qt.CheckState.Checked:
                groups.append([SearchTerm(phrase=it.text())])

        self.search_edit.apply_column_terms(self.col.field_name, groups)

    @_check_types.do
    def sync_from_text(self) -> None:
        """
        Check the items that the search text names for this column.
        """

        text = self.search_edit.toPlainText()
        result = parse(text, self.search_edit._schema)  # NOQA
        col_search = result.params.columns.get(self.col.field_name)
        checked_values = set()

        if col_search is not None:
            for group in col_search.groups:
                for term in group:
                    if term.phrase is not None:
                        checked_values.add(term.phrase.lower())
                    elif term.word is not None:
                        checked_values.add(term.word.lower())
                    elif term.value is not None:
                        checked_values.add(term.value.lower())

        self.list.blockSignals(True)
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.text().lower() in checked_values:
                item.setCheckState(QtCore.Qt.CheckState.Checked)
            else:
                item.setCheckState(QtCore.Qt.CheckState.Unchecked)

        self.list.blockSignals(False)

    @_check_types.do
    def clear(self) -> None:
        """
        Remove the column's clause and uncheck every item.
        """

        self.search_edit.apply_column_terms(self.col.field_name, [])
        self.sync_from_text()


class EnumFilterPanel(FKFilterPanel):
    """
    Checklist for a plain integer or enum column with no reference table.

    A thin alias of :class:`FKFilterPanel`, since the checklist works the same way.
    """


class RangeFilterPanel(_FilterPanelBase):
    """
    Minimum and maximum spin boxes for a numeric column.

    They are written into the search text as AND'd ``>=`` and ``<=`` terms.

    * min_ctrl: The minimum spin box.
    * max_ctrl: The maximum spin box.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget,
                 search_edit: SearchTextEdit, col: ColumnInfo,
                 lo: float, hi: float):
        """
        Build the spin boxes and the Apply and Reset buttons.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget

        :param search_edit: The search box.
        :type search_edit: SearchTextEdit

        :param col: The column.
        :type col: ColumnInfo

        :param lo: Smallest value of the column, the default minimum.
        :type lo: float

        :param hi: Largest value of the column, the default maximum.
        :type hi: float
        """

        super().__init__(parent, search_edit, col)
        self._lo_default, self._hi_default = lo, hi

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(QtWidgets.QLabel(f'<b>{col.label}</b>', self))

        form = QtWidgets.QFormLayout()
        self.min_ctrl = QtWidgets.QDoubleSpinBox(self)
        self.max_ctrl = QtWidgets.QDoubleSpinBox(self)
        for ctrl in (self.min_ctrl, self.max_ctrl):
            ctrl.setRange(-1.0e15, 1.0e15)
            ctrl.setDecimals(4)

        self.min_ctrl.setValue(lo)
        self.max_ctrl.setValue(hi)

        form.addRow('Min:', self.min_ctrl)
        form.addRow('Max:', self.max_ctrl)
        lay.addLayout(form)

        apply_btn = QtWidgets.QPushButton('Apply', self)
        apply_btn.clicked.connect(self._on_apply)
        lay.addWidget(apply_btn)

        reset = QtWidgets.QPushButton('Reset', self)
        reset.clicked.connect(self.clear)
        lay.addWidget(reset)
        lay.addStretch()

    @_check_types.do
    def _on_apply(self) -> None:
        """
        Write the range into the search text.

        A bound still at its default is left out, and with both at their defaults the
        clause is removed.
        """

        lo, hi = self.min_ctrl.value(), self.max_ctrl.value()
        terms = []

        if lo > self._lo_default:
            terms.append(SearchTerm(operator='>=', value=str(lo)))

        if hi < self._hi_default:
            terms.append(SearchTerm(operator='<=', value=str(hi)))

        if terms:
            groups = [terms]
        else:
            groups = []

        self.search_edit.apply_column_terms(self.col.field_name, groups)

    @_check_types.do
    def sync_from_text(self) -> None:
        """
        Set the spin boxes from the column's clause in the search text.

        ``>`` and ``>=`` set Min, ``<`` and ``<=`` set Max, and ``==`` sets both (the
        panel cannot tell strict from inclusive). ``!=`` has no min/max window that
        stands for "everything but one value", so it does not move the spin boxes. A
        column with no clause at all reverts both to their defaults, the same as Reset.
        """

        text = self.search_edit.toPlainText()
        result = parse(text, self.search_edit._schema)  # NOQA
        col_search = result.params.columns.get(self.col.field_name)

        lo = self._lo_default
        hi = self._hi_default

        if col_search is not None:
            for group in col_search.groups:
                for term in group:
                    if term.operator is None or term.value is None:
                        continue

                    try:
                        value = float(term.value)
                    except ValueError:
                        continue

                    if term.operator in ('>', '>='):
                        lo = value
                    elif term.operator in ('<', '<='):
                        hi = value
                    elif term.operator == '==':
                        lo = value
                        hi = value

        self.min_ctrl.blockSignals(True)
        self.max_ctrl.blockSignals(True)
        self.min_ctrl.setValue(lo)
        self.max_ctrl.setValue(hi)
        self.min_ctrl.blockSignals(False)
        self.max_ctrl.blockSignals(False)

    @_check_types.do
    def clear(self) -> None:
        """
        Reset both spin boxes and remove the column's clause.
        """

        self.min_ctrl.setValue(self._lo_default)
        self.max_ctrl.setValue(self._hi_default)
        self.search_edit.apply_column_terms(self.col.field_name, [])


# =====================================================================
# 4c. Results view -- reverted to the SAME EditorList-based page class
# today's part_search.py already uses (page_class, e.g.
# ui.editor_db.terminal.TerminalsPage), not a purpose-built model. It
# already owns its own windowed row cache/pagination, its own
# `set_filter(where_clause, params)` (synchronous from the caller's
# side), `.selected`/`get_obj_id()` for reading back the chosen row's
# id, and `itemSelected`/`itemUnselected` signals -- SearchDialog just
# feeds it the WHERE clause this module's own to_sql() built, exactly
# the same shape today's part_search.py already hands it, just sourced
# from the parsed search text instead of a hand-assembled predicate.
#
# Because set_filter() is synchronous, there's no async query phase
# left for a "Searching..." indicator to usefully cover once the
# results panel itself is EditorList -- see SearchDialog.do_search()
# for what this simplifies to. (The batched filter-assist-panel
# population in section 5/6 is unrelated and stays async via
# QueryScope -- that's a different query than the results themselves.)
# =====================================================================


class HelpDialog(QtWidgets.QDialog):
    """
    The plain language "How to Search" reference.

    It is not modal, is a child of the search dialog that opened it and is closed
    along with it. The sections are in the same fixed order for every table, with
    real column names substituted where a symbol applies and a red "not usable
    here" note in that place otherwise, because people remember where something was
    more reliably than what it said.
    """

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget, schema: TableSchema):
        """
        Build the help page for a table.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget

        :param schema: Schema of the searched table.
        :type schema: TableSchema
        """

        super().__init__(parent)
        self.setWindowTitle('How to Search')
        self.setModal(False)
        self.resize(560, 640)

        view = QtWidgets.QTextBrowser(self)
        view.setHtml(_build_help_html(schema))

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(view)


@_check_types.do
def _example_column(schema: TableSchema, kind: str) -> ColumnInfo | None:
    """
    Find the first column of a kind, for use in a help example.

    :param schema: The table's schema.
    :type schema: TableSchema

    :param kind: ``'text'``, ``'fk'`` or ``'numeric'``.
    :type kind: str

    :returns: The column, or ``None`` when the table has none.
    :rtype: ColumnInfo | None
    """

    for col in schema.columns.values():
        if col.kind == kind:
            return col


@_check_types.do
def _build_help_html(schema: TableSchema) -> str:
    """
    Build the HTML of the help page for a table.

    :param schema: The table's schema.
    :type schema: TableSchema

    :returns: The HTML.
    :rtype: str
    """

    text_col = (_example_column(schema, 'text') or
                _example_column(schema, 'fk'))

    fk_col = _example_column(schema, 'fk')
    numeric_col = _example_column(schema, 'numeric')

    eq_col = fk_col or text_col or numeric_col
    like_col = text_col or fk_col
    table_label = schema.table.replace('_', ' ').title()

    parts = ['<h2>How to Search</h2>',
             '<p>Just start typing, then press Search (or Enter) -- '
             'here is how to search more precisely when you need to.</p>',
             '<h3>Plain search</h3>']

    if text_col:
        parts.append(
            f'<p>Type any word or number and it is looked for in every '
            f'searchable column.<br>Example: <code>bracket</code> finds '
            f'anything mentioning &quot;bracket&quot; anywhere.</p>')
    else:
        parts.append('<p style="color:red">Not usable here -- '
                     f'{table_label} has no plain-text columns to search.</p>')

    parts.append('<h3>Search one specific column</h3>')
    example_col = text_col or fk_col or numeric_col
    if example_col:
        parts.append(
            f'<p>Type the column\'s name, then a colon, then a space, then '
            f'what you\'re looking for.<br>Example: '
            f'<code>{example_col.label.lower()}: bracket</code> only checks '
            f'that one column.</p>')

    parts.append('<h3>Exact phrases</h3>')
    parts.append(
        '<p>Put quotes around a phrase to require those exact words, in that '
        'exact order.<br>Example: <code>"right angle bracket"</code> only '
        'finds that exact phrase. Without quotes, the words can appear '
        'anywhere, in any order.</p>')

    parts.append('<h3>Searching for more than one thing at once</h3>')
    parts.append(
        '<p>Separate items with a comma to find rows matching ANY of '
        'them.<br>Example: <code>part number: "AB1234","AB5678"</code> '
        'finds either part number.</p>')

    parts.append('<h3>Fine-tuning with symbols</h3>')
    parts.append(
        '<p>For number columns, or columns with a fixed set of choices, put '
        'one of these symbols right before your answer (no space):</p><ul>')

    if eq_col:
        parts.append(
            f'<li><code>==</code> must match exactly -- Example: '
            f'<code>{eq_col.label.lower()}: =={_placeholder(eq_col)}</code></li>')

        parts.append(
            f'<li><code>!=</code> must NOT match -- Example: '
            f'<code>{eq_col.label.lower()}: !={_placeholder(eq_col)}</code></li>')
    else:
        parts.append(f'<li><code>==</code> / <code>!=</code> must (not) match exactly.'
                     f'<br><span style="color:red">Not usable here -- {table_label} '
                     f'has no columns to try this on.</span></li>')

    if like_col:
        parts.append(
            f'<li><code>~=</code> just needs to show up somewhere (a partial '
            f'match) -- Example: <code>{like_col.label.lower()}: ~=bracket</code></li>')
    else:
        parts.append(f'<li><code>~=</code> partial match.<br>'
                     f'<span style="color:red">Not usable here -- {table_label} '
                     f'has no text columns.</span></li>')

    if numeric_col:
        parts.append(
            f'<li><code>&gt;=</code> / <code>&lt;=</code> / <code>&gt;</code> / '
            f'<code>&lt;</code> at least / at most / more than / less than -- '
            f'Example: <code>{numeric_col.label.lower()}: &gt;=2.8</code></li>')

        parts.append(
            f'<li>Combine two with a space to search a range -- Example: '
            f'<code>{numeric_col.label.lower()}: &gt;=2 &lt;=3</code></li>')
    else:
        parts.append(f'<li><code>&gt;=</code> / <code>&lt;=</code> / <code>&gt;</code> / '
                     f'<code>&lt;</code> number comparisons.<br>'
                     f'<span style="color:red">Not usable here -- {table_label} '
                     f'has no number columns to compare this way.</span></li>')

    parts.append('</ul>')

    parts.append('<h3>Don\'t want to remember any of this?</h3>')

    parts.append('<p>Click the boxes on the left instead -- the right search text '
                 'gets typed in for you automatically.</p>')

    return ''.join(parts)


@_check_types.do
def _placeholder(col: ColumnInfo) -> str:
    """
    Get the example value the help shows for a column.

    :param col: The column.
    :type col: ColumnInfo

    :returns: ``'Male'`` for an FK column, else ``'example'``.
    :rtype: str
    """

    if col.kind == 'fk':
        return 'Male'

    return 'example'


# =====================================================================
# 5. SearchDialog
# =====================================================================

class SearchDialog(_dialog_base.BaseDialog):
    """
    Dialog that searches one catalog table and returns the chosen row's id.

    It has a search box, filter-assist panels and the table's own editor page class
    as the results list. OK is enabled once a row is selected.

    Public attributes:

    * table: The catalog table object.
    * page_class: Class of the results list.
    * mainframe: The main window.
    * conn: The database connector.
    * schema: :class:`TableSchema` of the table.
    * search_edit: The search box.
    * results: The results list, an instance of *page_class*.
    """

    @_check_types.do
    def __init__(self, parent: "_ui.MainFrame",
                 page_class: type["_editor_db_base.EditorList"],
                 table: "_glb_bases.TableBase", title: str,
                 initial_params: SearchParameters | None = None):
        """
        Build the dialog, run the first search and queue the filter panels.

        The first search uses *initial_params* if given, else it shows everything.

        :param parent: The main window.
        :type parent: :class:`~harness_designer.ui.MainFrame`

        :param page_class: Editor page class that lists the table.
        :type page_class: type[:class:`~harness_designer.ui.editor_db.base.EditorList`]

        :param table: The catalog table.
        :type table: :class:`~harness_designer.database.global_db.bases.TableBase`

        :param title: Dialog title.
        :type title: str

        :param initial_params: Search to write into the box when the dialog opens.
        :type initial_params: SearchParameters | None
        """

        super().__init__(parent, title=title, size=(1180, 780))

        self.table = table
        self.page_class = page_class
        self.mainframe = parent
        self.conn = parent.db_connector
        self._table_name = page_class.__table_name__
        self.schema = build_schema(
            self.conn, self._table_name, page_class.column_mapping)

        # field_name -> position in schema.columns (== column_mapping's
        # own declared order) -- filter-assist panels arrive out of
        # this order (numeric stats are one batched query, each FK
        # column is its own independent async query, see
        # _populate_filters/_add_filter_panel) and must be placed back
        # into it rather than left in arrival order.
        self._column_rank = {
            fn: i for i, fn in enumerate(self.schema.columns.keys())}

        self._help_window: HelpDialog | None = None
        self._filter_panels: list[_FilterPanelBase] = []

        # the queries run on connections of their own: they have to see what has been written
        self.conn.drain()
        self._scope = QueryScope(self.conn.db_name, self)

        self._build_ui()

        if initial_params is not None:
            self.search_edit.setPlainText(initial_params.to_text(self.schema))

        # Run the search immediately on open (whatever's currently in the
        # box -- the initial_params seed above, or blank for "show
        # everything") so every caller's dialog opens straight to results
        # instead of an empty grid waiting on a Search click.
        self.do_search()

        QtCore.QTimer.singleShot(0, self._populate_filters)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    @_check_types.do
    def _build_ui(self) -> None:
        """
        Build the search row, filter strip, status row and results list.

        The results list's activation handler is replaced, so that activating a row
        accepts the dialog instead of opening the editor.
        """

        outer = QtWidgets.QVBoxLayout(self.panel)

        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel('Search:', self.panel))

        self.search_edit = SearchTextEdit(
            self.panel, self.schema, self._table_name)

        self.search_edit.searchRequested.connect(self.do_search)
        self.search_edit.textChanged.connect(self._sync_filter_panels)
        top.addWidget(self.search_edit, 1)

        search_btn = QtWidgets.QPushButton('Search', self.panel)
        search_btn.setStyleSheet('padding-left: 12px; padding-right: 12px;')
        search_btn.clicked.connect(self.do_search)
        top.addWidget(search_btn)

        help_btn = QtWidgets.QPushButton('?', self.panel)
        help_btn.setFixedWidth(28)
        help_btn.setToolTip('How to search')
        help_btn.clicked.connect(self._show_help)
        top.addWidget(help_btn)

        outer.addLayout(top)

        self.filter_scroll = QtWidgets.QScrollArea(self.panel)
        self.filter_scroll.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        self.filter_scroll.setVerticalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.filter_scroll.setWidgetResizable(True)
        self.filter_scroll.setFixedHeight(PANEL_H + _FILTER_SCROLL_EXTRA)

        self._filter_container = QtWidgets.QWidget(self.panel)
        self.filter_sizer = QtWidgets.QHBoxLayout(self._filter_container)
        self.filter_sizer.setAlignment(QtCore.Qt.AlignmentFlag.AlignLeft)
        self.filter_scroll.setWidget(self._filter_container)
        outer.addWidget(self.filter_scroll)

        status_row = QtWidgets.QHBoxLayout()
        self.status = QtWidgets.QLabel('', self.panel)
        status_row.addWidget(self.status)

        # shown when a part number search finds nothing (see _offer_add_part)
        self._missing_part_number = ''
        self.add_part_button = QtWidgets.QPushButton('Add Part…', self.panel)
        self.add_part_button.setStyleSheet('padding-left: 12px; padding-right: 12px;')
        self.add_part_button.setAutoDefault(False)
        self.add_part_button.setVisible(False)
        self.add_part_button.clicked.connect(self._on_add_part)
        status_row.addWidget(self.add_part_button)
        status_row.addStretch(1)
        outer.addLayout(status_row)

        # Same page-class-driven results widget today's part_search.py
        # already uses (an EditorList subclass -- e.g. TerminalsPage) --
        # it owns its own windowed row cache/pagination and its own
        # `.selected`/`get_obj_id()`/`itemSelected`/`itemUnselected`;
        # this dialog just feeds it a WHERE clause (see do_search()).
        self.results = self.page_class(
            self.panel, self.mainframe, '', self.table)

        # The page class's activation handler normally opens the
        # editor's own edit dialog on double-click/Enter -- replace
        # that with search-mode accept, same as today's part_search.py.
        try:
            self.results.activated.disconnect()
        except Exception:  # NOQA
            pass

        self.results.activated.connect(self._on_row_activated)
        outer.addWidget(self.results, 1)

        ok_btn = self.button_box.button(
            QtWidgets.QDialogButtonBox.StandardButton.Ok)

        ok_btn.setEnabled(False)
        self.results.itemSelected.connect(lambda _row: ok_btn.setEnabled(True))
        self.results.itemUnselected.connect(lambda: ok_btn.setEnabled(False))

    @_check_types.do
    def _on_row_activated(self, index: QtCore.QModelIndex) -> None:
        """
        Select an activated row and accept the dialog.

        :param index: Index of the row.
        :type index: QtCore.QModelIndex
        """

        self.results.selected = index.row()

        if self.GetValue() is not None:
            self.accept()

    # ------------------------------------------------------------------
    # Filter-assist panel population (batched, per plan §5)
    # ------------------------------------------------------------------

    @_check_types.do
    def _populate_filters(self) -> None:
        """
        Query what the filter panels need and add them as the answers arrive.

        The numeric columns' limits are read with one query, and each FK column's
        values with a query of its own.
        """

        numeric_cols = [
            c for c in self.schema.columns.values() if c.kind == 'numeric']

        fk_cols = [c for c in self.schema.columns.values() if c.kind == 'fk']

        if numeric_cols:
            select = ', '.join(
                f'MIN(t.{c.field_name}), MAX(t.{c.field_name})' for c in numeric_cols)

            sql = f'SELECT {select} FROM {self._table_name} t;'

            @_check_types.do
            def _on_numeric(rows: list) -> None:
                """
                Add a range panel for each numeric column with a usable range.

                Columns whose limits are missing, not numbers or equal get no panel.

                :param rows: One row with a minimum and maximum per column.
                :type rows: list
                """

                if not rows:
                    return

                row = rows[0]
                for i, column in enumerate(numeric_cols):
                    lo, hi = row[i * 2], row[i * 2 + 1]
                    if lo is None or hi is None:
                        continue

                    # MIN()/MAX() over a column declared numeric can still
                    # come back holding whatever a bad row actually stored
                    # in it -- a numeric-looking TEXT value (needs a plain
                    # float() cast) or, seen in the wild, a genuinely blank
                    # '' (some catalog rows have an unset/unknown value for
                    # an optional numeric field, e.g. weight, stored as an
                    # empty string instead of NULL). RangeFilterPanel's own
                    # QDoubleSpinBox controls need real floats either way;
                    # a column that isn't usably numeric for ANY row here
                    # just doesn't get a range filter, same as the existing
                    # lo is None/hi is None skip above.
                    try:
                        lo, hi = float(lo), float(hi)
                    except (TypeError, ValueError):
                        continue

                    if lo == hi:
                        continue

                    panel = RangeFilterPanel(
                        self._filter_container, self.search_edit, column, lo, hi)

                    self._add_filter_panel(panel, column)

            self._scope.run(sql, [], _on_numeric)

        for col in fk_cols:
            sql = (f'SELECT DISTINCT r.{col.ref_field} FROM {self._table_name} t '
                   f'JOIN {col.ref_table} r ON t.{col.field_name} = r.id '
                   f'WHERE r.{col.ref_field} IS NOT NULL '
                   f'ORDER BY r.{col.ref_field} COLLATE NOCASE;')

            @_check_types.do
            def _on_fk(rows: list, column: ColumnInfo = col) -> None:
                """
                Add the checklist panel of one FK column.

                Its values are also offered for completion in the search box.

                :param rows: The distinct values, one per row.
                :type rows: list

                :param column: The column, bound when the function is defined.
                :type column: ColumnInfo
                """

                values = [r[0] for r in rows]
                if not values:
                    return

                panel = FKFilterPanel(
                    self._filter_container, self.search_edit, column, values)

                self._add_filter_panel(panel, column)
                self.search_edit.set_fk_values(column.field_name, values)
                panel.sync_from_text()

            self._scope.run(sql, [], _on_fk)

    @_check_types.do
    def _add_filter_panel(self, panel: _FilterPanelBase, col: ColumnInfo) -> None:
        """
        Insert a panel into the filter strip in column order.

        The position matches the column's rank in ``schema.columns`` (the declared
        order of ``column_mapping``), not arrival order. Each FK column is its own
        background query, so a later column can easily get its data first; appending in
        arrival order would scramble the strip relative to the order the fields are
        listed in everywhere else.

        :param panel: The panel.
        :type panel: _FilterPanelBase

        :param col: The panel's column.
        :type col: ColumnInfo
        """

        rank = self._column_rank[col.field_name]

        insert_at = len(self._filter_panels)
        for i, existing in enumerate(self._filter_panels):
            if self._column_rank[existing.col.field_name] >= rank:
                insert_at = i
                break

        self._filter_panels.insert(insert_at, panel)
        self.filter_sizer.insertWidget(insert_at, panel)

    @_check_types.do
    def _sync_filter_panels(self) -> None:
        """
        Set every filter panel's controls from the current search text.

        This keeps the panels in step whether the text changed by hand, by a panel or
        by a history recall. Panels that have not arrived yet are not affected.
        """

        for panel in self._filter_panels:
            panel.sync_from_text()

    # ------------------------------------------------------------------
    # Explicit search action (plan §9)
    # ------------------------------------------------------------------

    @_check_types.do
    def do_search(self) -> None:
        """
        Parse the search box text and filter the results with it.

        Problems are highlighted and the first one is shown instead of searching.
        Otherwise the result count, or a hint for a search that found nothing, is shown
        and the search is recorded in the history.
        """

        text = self.search_edit.toPlainText()
        result = parse(text, self.schema)

        if result.problems:
            self.search_edit.set_error_spans(
                [(p.start, p.end) for p in result.problems])

            self.status.setStyleSheet('color: red;')
            self.status.setText(result.problems[0].message)
            self.add_part_button.setVisible(False)

            return

        self.search_edit.set_error_spans([])
        self.status.setStyleSheet('')

        # set_filter() is synchronous from the caller's side (the page
        # class runs/counts the query itself) -- same as today's
        # part_search.py's own _push_filter_to_page, just fed a WHERE
        # clause built from the parsed search text instead of a hand-
        # assembled predicate.
        where_sql, params = to_sql(result.params, self.schema)
        self.results.set_filter(where_sql, params)
        total = self.results._row_count  # NOQA

        if total == 0:
            self.status.setText(self._zero_result_message(result.params))
        else:
            if total != 1:
                plural = 's'
            else:
                plural = ''

            self.status.setText(f'{total:,} result{plural}')

        self._offer_add_part(result.params, total)
        record_search(self._table_name, text)

    # ------------------------------------------------------------------
    # Adding a part that is not in the catalog
    # ------------------------------------------------------------------

    @_check_types.do
    def _offer_add_part(self, params: SearchParameters, total: int) -> None:
        """
        Show or hide the Add Part button.

        It is shown when a part number search found nothing and this table really has
        no part of that number (another filter in the search could be what hid it).

        :param params: The parsed search.
        :type params: SearchParameters

        :param total: Number of results.
        :type total: int
        """

        from .part_download import part_types as _part_types

        self._missing_part_number = ''
        number = ''

        if total == 0 and self._table_name in _part_types.PART_TYPES:
            number = _searched_part_number(params)

        if number:
            self.conn.execute(
                f'SELECT COUNT(*) FROM {self._table_name} WHERE part_number IN (?, ?);',
                [number, number.upper()])

            rows = self.conn.fetchall()

            if rows and not rows[0][0]:
                self._missing_part_number = number

        self.add_part_button.setVisible(bool(self._missing_part_number))

    @_check_types.do
    def _on_add_part(self, _: bool = False) -> None:
        """
        Run the part download dialog for the missing part number.

        Any parts added to this table are then searched for, so one can be picked.

        :param _: Checked state sent by the button, not used.
        :type _: bool
        """

        # imported here: it loads QtWebEngine, which is heavy
        from .part_download import dialog as _part_download_dialog

        dlg = _part_download_dialog.PartDownloadDialog(
            self, self.mainframe, self._table_name, self._missing_part_number)

        dlg.exec()

        numbers = [number for table, number in dlg.added if table == self._table_name]
        dlg.deleteLater()

        # show what was just added so it can be picked
        if numbers:
            params = SearchParameters.from_part_numbers(numbers)
            self.search_edit.setPlainText(params.to_text(self.schema))

        self.do_search()

    @_check_types.do
    def _zero_result_message(self, params: SearchParameters) -> str:
        """
        Make the message for a search with no results.

        Each column is dropped in turn, and the one whose removal alone gives the
        fewest (but some) results is suggested.

        :param params: The parsed search.
        :type params: SearchParameters

        :returns: The message.
        :rtype: str
        """

        columns = [c for c in params.columns.keys()]
        if len(columns) <= 1:
            return 'No matches.'

        best_column = None
        best_count = None

        for col_name in columns:
            trimmed = without_column(params, col_name)
            where_sql, sql_params = to_sql(trimmed, self.schema)
            if where_sql:
                where_clause = f'WHERE {where_sql}'
            else:
                where_clause = ''

            sql = f'SELECT COUNT(*) FROM {self._table_name} t {where_clause};'

            try:
                self.conn.execute(sql, sql_params)
                count = self.conn.fetchall()[0][0]
            except Exception:  # NOQA
                continue

            if count > 0 and (best_count is None or count < best_count):
                best_count, best_column = count, col_name

        if best_column is None:
            return 'No matches.'

        if best_column in self.schema.columns:
            label = self.schema.columns[best_column].label
        else:
            label = 'that part'

        return (f'No matches. Try removing "{label}" '
                f'from the search -- that alone would find {best_count}.')

    # ------------------------------------------------------------------
    # Help
    # ------------------------------------------------------------------

    @_check_types.do
    def _show_help(self) -> None:
        """
        Show the help dialog, creating it the first time.
        """

        if self._help_window is None:
            self._help_window = HelpDialog(self, self.schema)

        self._help_window.show()
        self._help_window.raise_()

    # ------------------------------------------------------------------
    # Lifecycle / accessors
    # ------------------------------------------------------------------

    @_check_types.do
    def done(self, result: int) -> None:
        """
        Close the help dialog and stop the query thread, then close.

        :param result: Dialog result code.
        :type result: int
        """

        if self._help_window is not None:
            self._help_window.close()

        self._scope.shutdown()

        super().done(result)

    @_check_types.do
    def GetValue(self) -> bytes | None:
        """
        Get the database id of the selected row.

        :returns: The id, or ``None`` when no row is selected or it cannot be read.
        :rtype: bytes | None
        """

        sel = self.results.selected
        if sel is None:
            return None

        try:
            # get_obj_id's query matches against SQL's 1-indexed RowNum;
            # self.results.selected is Qt's 0-indexed row.
            return self.results.get_obj_id(sel + 1)
        except Exception:  # NOQA
            return None
