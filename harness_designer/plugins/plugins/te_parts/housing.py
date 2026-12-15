# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``housings`` part."""

from typing import Any

import re

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


@_check_types.do
def _contact_sizes(record: _record.Record) -> list[float]:
    """
    Return the numeric contact sizes TE lists for a housing.

    A value written ``Size NN`` is the pin diameter of that contact size, and is
    left out when the size has no single diameter. Other values that contain a
    number are read as that number, except values containing ``K``.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: The sizes in mm.
    :rtype: list[float]
    """

    sizes = []

    for value in record.values('Contact Size'):
        match = re.fullmatch(r'Size\s+(\d+)', value.strip(), re.IGNORECASE)

        if match:
            size = int(match.group(1))

            if size in _common.CONTACT_SIZE_MM:
                sizes.append(_common.CONTACT_SIZE_MM[size])
        elif 'K' not in value:
            number = _record.NUMBER.search(value)

            if number is not None:
                sizes.append(float(number.group()))

    return sizes


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    """
    Read the ``housings`` fields from a TE record.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Field values by name, lengths in mm; ``None`` where TE did not
              say.
    :rtype: dict[str, Any]
    """

    kind = record.first('Connector & Housing Type', 'Circular Connector Type', 'Data Bus Connector Type',
                        'Docking Connector Style', 'Solar Connector Style', 'RF Connector Style')
    gender = _common.gender(kind)

    if gender is None:
        gender = _common.gender(record.first('Circular Connector Contact Type', 'Contact Type'))

    sealable = record.yes('Sealable')

    if sealable is not None:
        sealable = int(sealable)

    pins = record.number('Number of Positions', 'Number of Coaxial Contacts', 'Number of Cores')

    return dict(
        **_common.identity(record, ('Primary Product Color', 'Housing Color')),
        **_common.size(record),
        model3d=record.model3d,
        gender=gender,
        direction=_common.direction(record.first('Body Orientation', 'Receptacle Style', 'Header Orientation')),
        cavity_lock=_common.cavity_lock(record.first('Primary Locking Feature')),
        ip_rating=record.first('IP Rating'),
        seal_type=_common.seal_type(record.first('Seal Type', 'Connector Seal & Plug Type')),
        cpa_lock_type=record.first('Mating Retention Type'),
        sealing=sealable,
        rows=_common.whole(record.number('Number of Rows')),
        num_pins=_common.whole(pins),
        terminal_sizes=_contact_sizes(record),
        centerline=record.number('Centerline (Pitch)', to='mm'))


class HousingReader(_scraper.PartReader):
    """
    Read TE records that belong in the ``housings`` table.
    """

    table = 'housings'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Read one record as a ``housings`` part.

        :param record: TE's raw product record.
        :type record: dict

        :returns: Field values by name.
        :rtype: dict[str, Any]
        """

        return _read(_record.Record(record))
