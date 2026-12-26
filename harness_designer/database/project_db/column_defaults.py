# © 2025-2026 Kevin G. Schlosser

"""
The default value of a table column, as a Python value.

The schema (``create_database/*.py``) writes a column's default as an SQL literal, for
example ``'NULL'``, ``'1'``, ``'""'`` or ``"X'00000000000000000000000000000000'"``. A
row that is inserted gets every column filled in by the program, so the literal is read
here into the Python value the database would have stored.
"""

import re

from ... import check_types as _check_types


class NoDefaultType:
    """
    The type of :data:`NO_DEFAULT`.
    """

    def __repr__(self) -> str:
        return 'NO_DEFAULT'


# A column that has no ``DEFAULT`` clause in the schema. An insert has to give it a value
# when the column does not accept ``NULL``.
NO_DEFAULT = NoDefaultType()

DefaultValue = int | float | str | bytes | NoDefaultType | None

_BYTES_LITERAL = re.compile(r"^[xX]'([0-9a-fA-F]*)'$")


@_check_types.do
def _kind(data_type: str) -> str:
    """
    Say what Python type a column type holds.

    :param data_type: SQL type of the column, as the connector writes it (``INTEGER``,
                      ``REAL``, ``TEXT``, ``BLOB``, ``INT``, ``DOUBLE``, ``LONGTEXT``,
                      ``LONGBLOB`` or ``BINARY(16)``).
    :type data_type: str

    :returns: ``'int'``, ``'float'``, ``'text'`` or ``'bytes'``.
    :rtype: str
    """

    upper = data_type.upper()

    if 'INT' in upper:
        return 'int'

    if 'REAL' in upper or 'DOUBLE' in upper or 'FLOAT' in upper:
        return 'float'

    if 'TEXT' in upper or 'CHAR' in upper:
        return 'text'

    return 'bytes'


@_check_types.do
def python_default(literal: str | None, data_type: str) -> DefaultValue:
    """
    Read a column's SQL default literal into a Python value.

    * ``None`` (no default in the schema) gives :data:`NO_DEFAULT`.
    * ``NULL`` gives ``None``.
    * ``X'00FF'`` gives the bytes ``b'\\x00\\xff'``.
    * A quoted literal (``'...'`` or ``"..."``) gives its text, or the number written
      inside it for an integer or floating point column.
    * A bare number gives an ``int`` or a ``float`` according to the column type.

    :param literal: The ``default`` of the schema field.
    :type literal: str | None

    :param data_type: SQL type of the column.
    :type data_type: str

    :returns: The value the column holds when a row does not give one.
    :rtype: int | float | str | bytes | NoDefaultType | None

    :raises ValueError: The literal is not one of the forms above, or does not fit the
                        column type.
    """

    if literal is None:
        return NO_DEFAULT

    text = literal.strip()

    if text.upper() == 'NULL':
        return None

    match = _BYTES_LITERAL.match(text)

    if match is not None:
        return bytes.fromhex(match.group(1))

    kind = _kind(data_type)
    quoted = len(text) >= 2 and text[0] in ('"', "'") and text[-1] == text[0]

    if quoted:
        value = text[1:-1]

        if text[0] == "'":
            value = value.replace("''", "'")

    else:
        value = text

    try:
        if kind == 'int':
            return int(value)

        if kind == 'float':
            return float(value)

    except ValueError:
        raise ValueError(f'default {literal!r} is not a number for a {data_type} column') from None

    if kind == 'text' and quoted:
        return value

    raise ValueError(f'default {literal!r} cannot be read for a {data_type} column')
