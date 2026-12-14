# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``wires`` part."""

from typing import Any

import re

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


_RESISTANCE = re.compile(r'([\d.]+)\s*(m)?\s*(?:Ω|ohms?)\s*(?:/|per)\s*(km|1000\s*m|1000\s*ft|m|ft)', re.IGNORECASE)
_PER_KM = {'km': 1.0, '1000 m': 1.0, 'm': 1000.0, '1000 ft': 3.28084, 'ft': 3280.84}


@_check_types.do
def _resistance_1km(record: _record.Record) -> float | None:
    """
    Return the resistance per kilometre from TE's maximum resistance rating.

    Values given per metre or per foot, and in milliohms, are converted.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Ohms per km, or ``None`` when no rating can be read.
    :rtype: float | None
    """

    for value in record.values('Resistance Rating Conditions (Max)'):
        match = _RESISTANCE.search(value)

        if match:
            factor = _PER_KM.get(re.sub(r'\s+', ' ', match.group(3).lower()))

            if factor is None:
                continue

            if match.group(2):
                factor *= 0.001

            return round(float(match.group(1)) * factor, 4)

    return None


@_check_types.do
def _core_material(text: str | None) -> str | None:
    """
    Return the catalog name of a conductor material.

    :param text: TE's conductor material.
    :type text: str | None

    :returns: ``Copper`` or ``Aluminum``, with a plating prefix such as
              ``Tin-plated``, or ``None`` when it is neither metal.
    :rtype: str | None
    """

    if not text:
        return None

    low = text.lower()

    if 'alum' in low:
        base = 'Aluminum'
    elif 'copper' in low:
        base = 'Copper'
    else:
        return None

    for word, plating in (('silver', 'Silver'), ('tin', 'Tin'), ('nickel', 'Nickel'), ('gold', 'Gold')):
        if word in low:
            return f'{plating}-plated {base}'

    return base


@_check_types.do
def _conductor_count(record: _record.Record, style: str) -> int:
    """
    Work out how many conductors a cable has.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :param style: TE's cable style values joined together.
    :type style: str

    :returns: The stated count, else twice the number of pairs, else a count
              implied by the style or category, else ``1``.
    :rtype: int
    """

    count = record.number('Number of Conductors')
    pairs = record.number('Number of Pairs')

    if count:
        return int(count)

    if pairs:
        return int(pairs) * 2

    if 'Twisted Pair' in style or 'Twisted Pair' in record.category:
        return 2

    if 'Twisted Triple' in style:
        return 3

    return 1


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    """
    Read the ``wires`` fields from a TE record.

    A record without features gives only the identity fields.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Field values by name; ``None`` where TE did not say.
    :rtype: dict[str, Any]
    """

    if not record.has_features:
        return _common.identity(record)

    style = ' '.join(record.values('Cable Style'))
    count = _conductor_count(record, style)
    shielded = record.yes('Shielded')

    if shielded is None:
        shielded = bool(record.first('Shield Material', 'Shield Type'))

    mm2 = record.numbers('Wire Size', 'mm²')
    awgs = _common.awg_values(record)
    cross = None
    awg = None
    dia = None

    # the metric size wins: TE's AWG is a rounded stand in for it
    if mm2 and mm2[0] > 0:
        cross = mm2[0]
        awg = _common.awg_of_cross(cross)
        dia = _common.cross_dia(cross)
    elif awgs:
        awg = awgs[0]
        cross = _common.awg_cross(awg)
        dia = _common.awg_dia(awg)

    od = record.span('Outside Cable Diameter')

    if od is not None:
        od_mm = round(sum(od) / 2, 4)
    else:
        od_mm = None

    weight = record.number('Weight (Nominal)')

    if weight:
        weight = round(weight * 1000, 3)

    base_colors = record.values('Wire Color (Base)')
    cable_colors = record.values('Cable Color')
    stripes = [v for v in record.values('Wire Color (Stripe)') if v.lower() not in ('no stripe', 'none')]

    if count == 1:
        colors = base_colors + cable_colors
    else:
        colors = cable_colors
        stripes = []

    if colors:
        color = _common.color(colors[0])
    else:
        color = None

    if stripes:
        stripe = _common.color(stripes[0])
    else:
        stripe = None

    kind = ' '.join(record.values('Cable Type') + record.values('Cable Style')).lower()

    if record.category == 'Ribbon & Flat Cable':
        wire_type = 'Ribbon'
    elif 'coax' in kind:
        wire_type = 'Coaxial'
    else:
        wire_type = None

    # TE states the style (twisted) but not the lay, so 1.0 only marks it as twisted
    if 'Twisted' in record.category or 'Twisted' in style:
        tpi = 1.0
    else:
        tpi = None

    values = _common.identity(record)
    values.update(
        color=color,
        material=record.first('Jacket Material', 'Wire & Cable Insulation Material'),
        stripe_color=stripe,
        core_material=_core_material(record.first('Conductor Material')),
        num_conductors=count,
        shielded=int(shielded),
        tpi=tpi,
        wire_size_dia=dia,
        wire_size_cross=cross,
        wire_size_awg=awg,
        od_mm=od_mm,
        weight_1km=weight,
        resistance_1km=_resistance_1km(record),
        volts=record.number('Operating Voltage'),
        strands=_common.whole(record.number('Number of Strands')),
        wire_type=wire_type)

    return values


class WireReader(_scraper.PartReader):
    """
    Read TE records that belong in the ``wires`` table.
    """

    table = 'wires'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Read one record as a ``wires`` part.

        :param record: TE's raw product record.
        :type record: dict

        :returns: Field values by name.
        :rtype: dict[str, Any]
        """

        return _read(_record.Record(record))
