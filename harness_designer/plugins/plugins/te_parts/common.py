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

# The mating pin diameter (mm) of a "Size NN" contact. Only sizes whose diameter is the same on every TE part that states
# both are listed (Size 8 is 3.18 mm on some parts and 3.6 mm on others). The size number itself is never a measurement.
CONTACT_SIZE_MM = {22: 0.76, 20: 1.02, 16: 1.57, 12: 2.38}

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
    """
    Return the catalog's manufacturer name for a TE brand.

    Each TE brand (Raychem, AMP, Deutsch ...) is a manufacturer of its own.

    :param brand: The brand TE gives.
    :type brand: str | None

    :returns: The manufacturer name, ``TE Connectivity`` when there is no brand.
    :rtype: str
    """

    if not brand or not brand.strip():
        return MFG

    return _BRAND_NAMES.get(brand.strip().lower(), brand.strip())


@_check_types.do
def color(name: str | None) -> str | None:
    """
    Return the name the colors table uses for one of TE's color names.

    :param name: TE's color name.
    :type name: str | None

    :returns: The catalog name, the name itself when no translation is listed,
              or ``None`` for no name and for names that are not a color.
    :rtype: str | None
    """

    if not name:
        return None

    return _COLORS.get(name, name)


@_check_types.do
def temperatures(record: _record.Record) -> tuple[int | None, int | None]:
    """
    Return the minimum and maximum operating temperature of a part.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: ``(minimum, maximum)`` in degrees Celsius, rounded; either is
              ``None`` when TE does not give it.
    :rtype: tuple[int | None, int | None]
    """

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
    """
    Return the fields every part type has.

    When TE gives no product family, a brand whose name does not contain ``TE``
    is used as the family.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :param color_labels: Feature labels to take the color from, in order.
    :type color_labels: tuple[str, ...]

    :returns: Part number, description, manufacturer, family, series, color,
              image, data sheet, drawing and temperatures.
    :rtype: dict[str, Any]
    """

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
    """
    Return the dimensions and weight of a part.

    A product diameter, when given, is used for both the width and the height.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: ``length``, ``width`` and ``height`` in mm and ``weight`` in g.
    :rtype: dict[str, Any]
    """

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
    """
    Return the diameter of an AWG size.

    :param awg: The AWG number.
    :type awg: int

    :returns: Diameter in mm.
    :rtype: float
    """

    return round(0.127 * 92 ** ((36 - awg) / 39), 4)


@_check_types.do
def awg_cross(awg: int) -> float:
    """
    Return the cross section of an AWG size.

    :param awg: The AWG number.
    :type awg: int

    :returns: Area in mm².
    :rtype: float
    """

    return round(math.pi / 4 * awg_dia(awg) ** 2, 4)


@_check_types.do
def cross_dia(cross: float) -> float:
    """
    Return the diameter of a round conductor with a given cross section.

    :param cross: Area in mm².
    :type cross: float

    :returns: Diameter in mm.
    :rtype: float
    """

    return round(2 * math.sqrt(cross / math.pi), 4)


@_check_types.do
def awg_of_cross(cross: float) -> int:
    """
    Return the nearest AWG size for a cross section.

    :param cross: Area in mm²; must be positive.
    :type cross: float

    :returns: The AWG number.
    :rtype: int
    """

    d_in = 2 * math.sqrt(cross / math.pi) / 25.4
    return int(round(36 - 39 * math.log(d_in / 0.005, 92)))


@_check_types.do
def awg_values(record: _record.Record) -> list[int]:
    """
    Return the plain AWG sizes of a part.

    A size such as ``2/0`` is left out, because it is not a number of the series
    the column holds.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: The AWG numbers.
    :rtype: list[int]
    """

    return [int(float(v)) for v in record.values('Wire Size', 'AWG') if re.fullmatch(r'\d+(\.0+)?', v.strip())]


@_check_types.do
def _cross_sizes(low: float, high: float) -> dict[str, Any]:
    """
    Return the wire size fields for a range of cross sections.

    :param low: Smallest area, mm².
    :type low: float

    :param high: Largest area, mm².
    :type high: float

    :returns: The ``wire_size_cross_*`` and ``wire_size_dia_*`` fields.
    :rtype: dict[str, Any]
    """

    return dict(wire_size_cross_min=low, wire_size_cross_max=high, wire_size_dia_min=cross_dia(low),
                wire_size_dia_max=cross_dia(high))


@_check_types.do
def wire_size_range(record: _record.Record) -> dict[str, Any]:
    """
    Return the range of wire a terminal, splice or seal takes.

    The range comes from the ``Wire Size`` features, or for power cable parts
    from the compatible conductor cross section range.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: The ``wire_size_*`` fields, empty when TE gives no usable size.
              The AWG fields are left out when the smallest AWG number is
              negative.
    :rtype: dict[str, Any]
    """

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
    """
    Return the catalog name of a plating material.

    :param text: TE's description of the plating.
    :type text: str | None

    :returns: The metal's name, the text itself when no known metal is in it, or
              ``None`` for no text and for unplated parts.
    :rtype: str | None
    """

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
    """
    Return ``Male`` or ``Female`` for one of TE's connector or contact types.

    :param text: TE's type name.
    :type text: str | None

    :returns: The gender, or ``None`` when the type is not one of the known
              ones.
    :rtype: str | None
    """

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
    """
    Return the catalog name of a cable exit or body orientation.

    :param text: TE's orientation.
    :type text: str | None

    :returns: ``Straight``, ``90°`` or ``None``.
    :rtype: str | None
    """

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
    """
    Return the catalog name of a terminal locking feature.

    :param text: TE's locking feature.
    :type text: str | None

    :returns: The catalog name, or ``None`` when it is not a known one.
    :rtype: str | None
    """

    return _CAVITY_LOCKS.get((text or '').lower())


@_check_types.do
def seal_type(text: str | None) -> str | None:
    """
    Return a seal type with its parenthesised remarks removed.

    :param text: TE's seal type.
    :type text: str | None

    :returns: The type, or ``None`` when there is no text.
    :rtype: str | None
    """

    if not text:
        return None

    return re.sub(r'\s*\(.*?\)', '', text).strip()


@_check_types.do
def whole(value: float | None) -> int | None:
    """
    Truncate a number to an integer, keeping ``None``.

    :param value: The number.
    :type value: float | None

    :returns: The integer part, or ``None``.
    :rtype: int | None
    """

    if value is None:
        return None

    return int(value)
