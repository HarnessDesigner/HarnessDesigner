# © 2025-2026 Kevin G. Schlosser

"""Values guessed from a part's description, for any manufacturer.

Everything returned here is a guess: the dialog marks it for the user to check.
"""

from typing import Any

import re

from ... import check_types as _check_types


_POSITIONS = re.compile(r'\b(\d{1,3})\s*[- ]?\s*(?:WAYS?|POSITIONS?|POSNS?|POS|PINS?|CAVIT(?:Y|IES)|CAV|CIRCUITS?|CKT|WY|P)\b')

# whole words only; the value is the color's name in the colors table
_COLORS = {
    'BLACK': 'Black', 'BLK': 'Black', 'WHITE': 'White', 'WHT': 'White', 'GRAY': 'Gray', 'GREY': 'Gray', 'GRY': 'Gray',
    'RED': 'Red', 'ORANGE': 'Orange', 'ORG': 'Orange', 'YELLOW': 'Yellow', 'YEL': 'Yellow', 'GREEN': 'Green',
    'GRN': 'Green', 'BLUE': 'Blue', 'BLU': 'Blue', 'VIOLET': 'Violet', 'PURPLE': 'Violet', 'BROWN': 'Brown',
    'BRN': 'Brown',
}

# the first match wins, so the narrower words come first
_TABLES = (
    (r'\bTPA\b|TERMINAL POSITION ASSURANCE|SECONDARY LOCK', 'tpa_locks'),
    (r'\bCPA\b|CONNECTOR POSITION ASSURANCE', 'cpa_locks'),
    (r'\bSEALS?\b|CAVITY PLUG', 'seals'),
    (r'\bBOOT\b', 'boots'),
    (r'\bSPLICE\b', 'splices'),
    (r'\bCOVER\b|\bCAP\b|BACKSHELL', 'covers'),
    (r'HOUSING|\bHSG\b|\bHDR\b|\bCONNECTOR\b|\bCONN\b|\bPLUG\b|\bRECEPTACLE\b', 'housings'),
    (r'TERMINAL|\bCONTACT\b', 'terminals'),
)

_PIN_FIELDS = {'housings': 'num_pins', 'covers': 'pins', 'tpa_locks': 'pins', 'cpa_locks': 'pins'}


@_check_types.do
def guess_table(text: str) -> str | None:
    """
    Return the catalog table a part's description suggests.

    :param text: The description.
    :type text: str

    :returns: The table of the first matching pattern, or ``None`` when none
              does.
    :rtype: str | None
    """

    upper = text.upper()

    for pattern, table in _TABLES:
        if re.search(pattern, upper):
            return table

    return None


@_check_types.do
def guess_values(text: str, table: str) -> dict[str, Any]:
    """
    Return the field values a part's description suggests.

    A position count, the first color word and, for housings and terminals, the
    gender and sealing are looked for.

    :param text: The description.
    :type text: str

    :param table: Catalog table of the part.
    :type table: str

    :returns: Values by field name; all of them are guesses.
    :rtype: dict[str, Any]
    """

    upper = text.upper()
    values: dict[str, Any] = {}

    pin_field = _PIN_FIELDS.get(table)

    if pin_field is not None:
        match = _POSITIONS.search(upper)

        if match is not None:
            values[pin_field] = int(match.group(1))

    for word in re.findall(r'[A-Z]+', upper):
        if word in _COLORS:
            values['color'] = _COLORS[word]
            break

    if table in ('housings', 'terminals'):
        # a socket housing takes female terminals, a pin or tab housing male ones
        if re.search(r'\bFEMALE\b|\bFEM\b|\bSOCKET (?:HOUSING|HSG)\b', upper):
            values['gender'] = 'Female'
        elif re.search(r'\bMALE\b|\b(?:PIN|TAB) (?:HOUSING|HSG)\b', upper):
            values['gender'] = 'Male'

        if re.search(r'\bUNSEALED\b|\bUNSLD\b', upper):
            values['sealing'] = 0
        elif re.search(r'\bSEALED\b|\bSLD\b', upper):
            values['sealing'] = 1

    return values
