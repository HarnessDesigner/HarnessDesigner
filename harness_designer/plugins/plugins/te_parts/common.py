# © 2025-2026 Kevin G. Schlosser

"""What more than one TE reader needs.

A reader returns every field it looked for; a ``None`` value means TE did not
say, and the provider drops it.
"""

from typing import Any

import math
import re

from harness_designer import check_types as _check_types
from . import record as _record


MFG = 'TE Connectivity'

# each TE brand (Raychem, AMP, Deutsch ...) is a manufacturer of its own
_BRAND_NAMES = {'te connectivity': MFG, 'te': MFG, 'deutsch': 'Deutsch'}

# TE's color names that the colors table spells differently
_COLORS = {
    'Blue - Transluscent': 'Blue', 'Red - Green': 'Red', 'Blue - Green': 'Blue Green', 'Yellow - Green': 'Yellow Green',
    'Brown - Green': 'Brown', 'Violet - Green': 'Violet', 'Black - Orange': 'Black', 'Clear': 'Light Gray',
    'Yellow - Translucent': 'Yellow', 'Rust Red': 'Rust', 'Red-Orange': 'Red Orange', 'Green & Yellow': 'Green Yellow',
    'Black Matte': 'Black Shadows', 'Beige White': 'Beige', 'Emerald Green': 'Emerald', 'Ivory': 'Vanilla',
    'Cream Yellow': 'Arylide Yellow', 'Metalized Silver': 'Silver', 'Gray & Dark Gray': 'Gray', 'None': None,
    'Purple': 'Violet', 'Natural': None, 'Bright': None,
}

_PLATINGS = (('gold', 'Gold'), ('silver', 'Silver'), ('tin', 'Tin'), ('nickel', 'Nickel'), ('zinc', 'Zinc'),
             ('copper', 'Copper'), ('aluminum', 'Aluminum'), ('titanium', 'Titanium'))

_MALE = ('plug', 'housing for male terminals', 'tab housing', 'connector with male terminals',
         'circular connector plug', 'pin', 'tab', 'blade', 'solder cup pin', 'pc tail pin', 'tongue')
_FEMALE = ('receptacle', 'jack', 'housing for female terminals', 'circular connector receptacle', 'socket',
           'solder cup socket', 'pc tail socket')

_CAVITY_LOCKS = {
    'locking lance': 'Locking Lance', 'clean body': 'Clean Body', 'integrated in housing': 'Cavity Lock',
    'contact retainer': 'Cavity Lock', 'on the terminal': 'Clean Body', 'press-fit': 'Press Fit',
    'overmolded': 'Molded On'
}


@_check_types.do
def manufacturer(brand: str | None) -> str:
    if not brand or not brand.strip():
        return MFG

    return _BRAND_NAMES.get(brand.strip().lower(), brand.strip())


@_check_types.do
def color(name: str | None) -> str | None:
    if not name:
        return None

    return _COLORS.get(name, name)


@_check_types.do
def temperatures(record: _record.Record) -> tuple[int | None, int | None]:
    """The minimum and maximum operating temperature in °C."""
    span = record.span('Operating Temperature Range')

    if span is not None:
        return int(round(span[0])), int(round(span[1]))

    low = record.number('Operating Temperature (Min)')
    high = record.number('Operating Temperature (Max)')

    if low is not None:
        low = int(round(low))

    if high is not None:
        high = int(round(high))

    return low, high


@_check_types.do
def identity(record: _record.Record, color_labels: tuple[str, ...] = ('Primary Product Color',)) -> dict[str, Any]:
    """The fields every part type has."""
    family = record.family
    brand = record.brand

    if family is None and brand and 'TE' not in brand:
        family = brand

    low, high = temperatures(record)

    return dict(part_number=record.part_number, description=record.description, mfg=manufacturer(brand),
                family=family, series=record.series, color=color(record.first(*color_labels)), image=record.image,
                datasheet=record.datasheet, cad=record.cad, min_temp=low, max_temp=high)


@_check_types.do
def size(record: _record.Record) -> dict[str, Any]:
    """length, width, height in mm and weight in g."""
    width = record.number('Connector Width', 'Product Width', to='mm')
    height = record.number('Connector Height', 'Product Height', to='mm')
    diameter = record.number('Product Diameter', to='mm')

    if diameter:
        width = diameter
        height = diameter

    return dict(length=record.number('Connector Length', 'Assembly Length', 'Product Length', to='mm'), width=width,
                height=height, weight=record.number('Product Weight', 'Terminal & Contact Weight', to='g'))


@_check_types.do
def awg_dia(awg: int) -> float:
    return round(0.127 * 92 ** ((36 - awg) / 39), 4)


@_check_types.do
def awg_cross(awg: int) -> float:
    return round(math.pi / 4 * awg_dia(awg) ** 2, 4)


@_check_types.do
def cross_dia(cross: float) -> float:
    return round(2 * math.sqrt(cross / math.pi), 4)


@_check_types.do
def awg_of_cross(cross: float) -> int:
    d_in = 2 * math.sqrt(cross / math.pi) / 25.4
    return int(round(36 - 39 * math.log(d_in / 0.005, 92)))


@_check_types.do
def awg_values(record: _record.Record) -> list[int]:
    """The plain AWG sizes (a ``2/0`` is not a number of the series the column holds)."""
    return [int(float(v)) for v in record.values('Wire Size', 'AWG') if re.fullmatch(r'\d+(\.0+)?', v.strip())]


@_check_types.do
def _cross_sizes(low: float, high: float) -> dict[str, Any]:
    return dict(wire_size_cross_min=low, wire_size_cross_max=high, wire_size_dia_min=cross_dia(low),
                wire_size_dia_max=cross_dia(high))


@_check_types.do
def wire_size_range(record: _record.Record) -> dict[str, Any]:
    """The ``wire_size_*`` fields of a terminal, splice or seal (the range of wire it takes)."""
    cross = record.numbers('Wire Size', 'mm²')
    awg = awg_values(record)

    if not cross and not awg:
        # power cable parts give the conductor range as a cross-section ("95 - 240")
        text = ' '.join(record.values('Compatible Conductor Cross-Section Range', 'mm²'))
        cross = [float(v) for v in re.findall(r'\d*\.?\d+', text)]
        cross = [v for v in cross if v > 0]

        if not cross:
            return {}

    if cross:
        cross = [v for v in cross if v > 0]

    if cross:
        sizes = _cross_sizes(min(cross), max(cross))
        awgs = awg or [awg_of_cross(min(cross)), awg_of_cross(max(cross))]
    elif awg:
        crosses = [awg_cross(a) for a in awg]
        sizes = _cross_sizes(min(crosses), max(crosses))
        awgs = awg
    else:
        return {}

    if min(awgs) >= 0:
        sizes['wire_size_awg_min'] = min(awgs)
        sizes['wire_size_awg_max'] = max(awgs)

    return sizes


@_check_types.do
def plating(text: str | None) -> str | None:
    if not text:
        return None

    low = text.lower()

    if 'unplated' in low or low in ('none', 'non-plating'):
        return None

    for word, name in _PLATINGS:
        if word in low:
            return name

    return text


@_check_types.do
def gender(text: str | None) -> str | None:
    if not text:
        return None

    low = text.lower()

    if low in _MALE:
        return 'Male'

    if low in _FEMALE:
        return 'Female'

    return None


@_check_types.do
def direction(text: str | None) -> str | None:
    if not text:
        return None

    low = text.strip().lower()

    if low in ('straight', '180', '180°'):
        return 'Straight'

    if low in ('right angle', '90', '90°'):
        return '90°'

    return None


@_check_types.do
def cavity_lock(text: str | None) -> str | None:
    return _CAVITY_LOCKS.get((text or '').lower())


@_check_types.do
def seal_type(text: str | None) -> str | None:
    if not text:
        return None

    return re.sub(r'\s*\(.*?\)', '', text).strip()


@_check_types.do
def whole(value: float | None) -> int | None:
    if value is None:
        return None

    return int(value)
