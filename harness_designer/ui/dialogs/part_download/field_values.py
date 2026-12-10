# © 2025-2026 Kevin G. Schlosser

"""Field text and values, field states, and what selected text can be used for.

No Qt here.
"""

from typing import Any

import dataclasses
import enum
import re

from . import part_types as _part_types
from .... import check_types as _check_types


class State(enum.Enum):
    #: entered by the user or read from the manufacturer's data
    ENTERED = 'entered'
    #: untouched, and there is a default
    DEFAULT = 'default'
    #: empty, and there is no default
    MISSING = 'missing'
    #: worked out from the description: it needs checking
    REVIEW = 'review'


# where a field's text came from
SOURCE_DEFAULT = 'default'
SOURCE_ENTERED = 'entered'
SOURCE_REVIEW = 'review'


@_check_types.do
def state_of(spec: _part_types.FieldSpec, text: str, source: str) -> State:
    if not text.strip() or source == SOURCE_DEFAULT:
        if spec.default is None:
            return State.MISSING

        return State.DEFAULT

    if source == SOURCE_REVIEW:
        return State.REVIEW

    return State.ENTERED


@_check_types.do
def format_value(spec: _part_types.FieldSpec, value: Any) -> str:
    """The text a field shows for ``value``."""
    if value is None:
        return ''

    if spec.kind == _part_types.BOOL:
        if value:
            return 'Yes'

        return 'No'

    if isinstance(value, (list, tuple)):
        return ', '.join(format_value_item(item) for item in value)

    return format_value_item(value)


@_check_types.do
def format_value_item(value: Any) -> str:
    if isinstance(value, float):
        return f'{round(value, 4):g}'

    return str(value)


@_check_types.do
def parse_value(spec: _part_types.FieldSpec, text: str, choices: list[str]) -> Any:
    """The value of a field's text, ``None`` when it is empty. Raises ``ValueError`` when the text does not fit."""
    text = text.strip()

    if not text:
        return None

    if spec.kind in (_part_types.INT, _part_types.TEMPERATURE):
        try:
            return int(text)
        except ValueError:
            raise ValueError(f'{spec.label} needs a whole number.') from None

    if spec.kind == _part_types.FLOAT:
        try:
            return float(text)
        except ValueError:
            raise ValueError(f'{spec.label} needs a number.') from None

    if spec.kind == _part_types.BOOL:
        if text.lower() == 'yes':
            return 1

        if text.lower() == 'no':
            return 0

        raise ValueError(f'{spec.label} is either Yes or No.')

    if spec.kind in (_part_types.FLOAT_LIST, _part_types.INT_LIST, _part_types.TEXT_LIST):
        items = [item.strip() for item in text.split(',') if item.strip()]

        try:
            if spec.kind == _part_types.FLOAT_LIST:
                return [float(item) for item in items]

            if spec.kind == _part_types.INT_LIST:
                return [int(item) for item in items]
        except ValueError:
            raise ValueError(f'{spec.label} needs numbers separated by commas.') from None

        return items

    if spec.kind == _part_types.CHOICE and not spec.open_choice:
        match = match_choice(text, choices)

        if match is None:
            raise ValueError(f'"{text}" is not one of the choices for {spec.label}.')

        return match

    return text


@_check_types.do
def match_choice(text: str, choices: list[str]) -> str | None:
    """The choice that is ``text`` (ignoring case), ``None`` when there is none."""
    wanted = text.strip().lower()

    for choice in choices:
        if choice.lower() == wanted:
            return choice

    return None


# ---------------------------------------------------------------------------------------------------------------------
# selected text -> fields
# ---------------------------------------------------------------------------------------------------------------------

# the groups an option is listed under, in menu order
GROUP_URL = 'Link fields'
GROUP_RANGE = 'Range'
GROUP_NUMBER = 'Number fields'
GROUP_CHOICE = 'Choice fields'
GROUP_LIST = 'Add to list'
GROUP_TEXT = 'Text fields'
GROUPS = (GROUP_URL, GROUP_RANGE, GROUP_NUMBER, GROUP_CHOICE, GROUP_LIST, GROUP_TEXT)

_MAX_SELECTION = 500

_URL = re.compile(r'^(?:https?|file)://\S+$', re.IGNORECASE)

_NUMBER_TEXT = r'[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|[-+−]?\.\d+'
# a number, optionally followed by a short unit
_NUMBER = re.compile(rf'^({_NUMBER_TEXT})\s*([^\d\s,;][^\d,;]{{0,11}}|mm²|mm2)?$')
_RANGE = re.compile(rf'^({_NUMBER_TEXT})\s*([^\d\s]{{0,4}}?)\s*(?:–|—|~|\bto\b|\.\.\.|(?<=\s)-(?=\s))\s*'
                    rf'({_NUMBER_TEXT})\s*([^\d\s,;][^\d,;]{{0,11}}|mm²|mm2)?$', re.IGNORECASE)

# unit as written -> (family, factor into the family's unit, offset applied before the factor)
_UNITS = {
    'mm': ('mm', 1.0, 0.0), 'cm': ('mm', 10.0, 0.0), 'in': ('mm', 25.4, 0.0), '"': ('mm', 25.4, 0.0),
    'inch': ('mm', 25.4, 0.0), 'inches': ('mm', 25.4, 0.0),
    'g': ('g', 1.0, 0.0), 'kg': ('g', 1000.0, 0.0), 'mg': ('g', 0.001, 0.0), 'oz': ('g', 28.3495, 0.0),
    'lb': ('g', 453.592, 0.0), 'lbs': ('g', 453.592, 0.0),
    '°c': ('°C', 1.0, 0.0), 'c': ('°C', 1.0, 0.0), '℃': ('°C', 1.0, 0.0), '°f': ('°C', 5.0 / 9.0, -32.0),
    'f': ('°C', 5.0 / 9.0, -32.0),
    'ma': ('mA', 1.0, 0.0), 'a': ('mA', 1000.0, 0.0), 'amp': ('mA', 1000.0, 0.0), 'amps': ('mA', 1000.0, 0.0),
    'v': ('V', 1.0, 0.0), 'vdc': ('V', 1.0, 0.0), 'vac': ('V', 1.0, 0.0), 'volts': ('V', 1.0, 0.0),
    'mm²': ('mm²', 1.0, 0.0), 'mm2': ('mm²', 1.0, 0.0),
    'awg': ('AWG', 1.0, 0.0), 'ω': ('Ω', 1.0, 0.0), 'ohm': ('Ω', 1.0, 0.0), 'ohms': ('Ω', 1.0, 0.0),
}

# the field pairs a range can fill: (low field, high field, label)
_PAIRS = (
    ('min_temp', 'max_temp', 'Minimum and Maximum Temperature'),
    ('min_dia', 'max_dia', 'Minimum and Maximum Diameter'),
    ('wire_size_dia_min', 'wire_size_dia_max', 'Wire Diameter Range'),
    ('wire_size_cross_min', 'wire_size_cross_max', 'Wire Cross Section Range'),
    ('wire_size_awg_min', 'wire_size_awg_max', 'Wire AWG Range'),
)

_NUMERIC_KINDS = (_part_types.INT, _part_types.FLOAT, _part_types.TEMPERATURE)


@dataclasses.dataclass(frozen=True)
class Assignment:
    field: str
    text: str
    append: bool = False


@dataclasses.dataclass(frozen=True)
class Option:
    group: str
    label: str
    assignments: tuple[Assignment, ...]


@_check_types.do
def _convert(spec: _part_types.FieldSpec, number: float, unit: str) -> str | None:
    """``number`` written in ``unit`` as the text of ``spec``, ``None`` when it is not a value of that field."""
    known = _UNITS.get(unit.strip().lower().rstrip('.'))

    if known is not None and spec.unit:
        family, factor, offset = known

        # "g" is both grams and a vibration level
        if family != spec.unit:
            return None

        number = (number + offset) * factor

    elif known is not None and not spec.unit:
        # a measurement does not go into a count
        return None

    if spec.kind == _part_types.TEMPERATURE:
        return str(int(round(number)))

    if spec.kind in (_part_types.INT, _part_types.INT_LIST):
        if abs(number - round(number)) > 1e-6:
            return None

        return str(int(round(number)))

    return format_value_item(float(number))


@_check_types.do
def _to_number(text: str) -> float:
    return float(text.replace(',', '').replace('−', '-'))


@_check_types.do
def options_for(selection: str, link: str, specs: tuple[_part_types.FieldSpec, ...],
                choices: dict[str, list[str]]) -> list[Option]:
    """What the selected text and / or a link can be used as, among ``specs``."""
    options: list[Option] = []
    text = ' '.join(selection.split())

    if _URL.match(text):
        url = text
    else:
        url = link

    if url:
        for spec in specs:
            if spec.kind == _part_types.URL:
                options.append(Option(GROUP_URL, spec.label, (Assignment(spec.name, url),)))

    if not text or len(text) > _MAX_SELECTION or _URL.match(text):
        return options

    by_name = {spec.name: spec for spec in specs}
    range_match = _RANGE.match(text)
    number_match = _NUMBER.match(text)

    if range_match is not None:
        unit = (range_match.group(4) or range_match.group(2) or '').strip()
        low = _to_number(range_match.group(1))
        high = _to_number(range_match.group(3))

        for low_name, high_name, label in _PAIRS:
            if low_name not in by_name or high_name not in by_name:
                continue

            low_text = _convert(by_name[low_name], low, unit)
            high_text = _convert(by_name[high_name], high, unit)

            if low_text is None or high_text is None:
                continue

            options.append(Option(GROUP_RANGE, f'{label}: {low_text} to {high_text}',
                                  (Assignment(low_name, low_text), Assignment(high_name, high_text))))

    if number_match is not None:
        number = _to_number(number_match.group(1))
        unit = (number_match.group(2) or '').strip()
        whole = '.' not in number_match.group(1)

        # whole numbers list the whole number fields first
        ordered = sorted(specs, key=lambda s: (s.kind == _part_types.FLOAT) is whole)

        for spec in ordered:
            if spec.kind not in _NUMERIC_KINDS and spec.kind not in (_part_types.FLOAT_LIST, _part_types.INT_LIST):
                continue

            value = _convert(spec, number, unit)

            if value is None:
                continue

            if spec.kind in _NUMERIC_KINDS:
                options.append(Option(GROUP_NUMBER, f'{spec.label} = {value}', (Assignment(spec.name, value),)))
            else:
                options.append(Option(GROUP_LIST, f'{spec.label} + {value}',
                                      (Assignment(spec.name, value, True),)))

    for spec in specs:
        if spec.kind == _part_types.CHOICE:
            match = match_choice(text, choices.get(spec.name, []))

            if match is not None:
                options.append(Option(GROUP_CHOICE, f'{spec.label} = {match}', (Assignment(spec.name, match),)))
            elif spec.open_choice and number_match is None and range_match is None:
                options.append(Option(GROUP_TEXT, spec.label, (Assignment(spec.name, text),)))

        elif spec.kind == _part_types.BOOL:
            if text.lower() in ('yes', 'no'):
                options.append(Option(GROUP_CHOICE, f'{spec.label} = {text.title()}',
                                      (Assignment(spec.name, text.title()),)))

        elif spec.kind == _part_types.TEXT:
            options.append(Option(GROUP_TEXT, spec.label, (Assignment(spec.name, text),)))

        elif spec.kind == _part_types.TEXT_LIST and ' ' not in text:
            options.append(Option(GROUP_LIST, f'{spec.label} + {text}', (Assignment(spec.name, text, True),)))

    return options
