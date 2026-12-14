# © 2025-2026 Kevin G. Schlosser

"""A TE record as a ``terminals`` part."""

from typing import Any

from harness_designer import check_types as _check_types
from harness_designer.plugins import scraper as _scraper
from . import common as _common
from . import record as _record


# The mating pin diameter (mm) of a "Size NN" contact. Only sizes whose diameter is the same on every TE part that states
# both are listed (Size 8 is 3.18 mm on some parts and 3.6 mm on others). The size number itself is never a measurement.
_CONTACT_SIZE_MM = {22: 0.76, 20: 1.02, 16: 1.57, 12: 2.38}


@_check_types.do
def _contact_size(record: _record.Record) -> int | None:
    """
    Return the number of a ``Size NN`` contact size.

    Values such as ``.64mm`` and ``8mm`` are measurements, not sizes.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: The size number, or ``None``.
    :rtype: int | None
    """

    value = (record.first('Contact Size') or '').strip()

    if not value.startswith('Size ') or not value[5:].strip().isdigit():
        return None

    return int(value[5:].strip())


@_check_types.do
def _round_contact(record: _record.Record) -> tuple[int | None, float | None]:
    """
    Work out whether a contact is round and how big its mating part is.

    A part is round when it states a mating pin or contact diameter, a round
    contact shape or a ``Size NN`` contact size. The blade size is always a
    measurement in mm.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: ``(round_terminal, blade_size)`` with ``round_terminal`` as ``1``
              or ``0``; both are ``None`` when TE says nothing about either.
    :rtype: tuple[int | None, float | None]
    """

    diameter = record.number('Mating Pin Diameter', 'Contact Diameter', to='mm')
    size = _contact_size(record)

    # TE labels the inch value of some AMP contacts "mm" (a Size 22 pin is ".03 mm"): no crimp pin is that thin
    if diameter and diameter < 0.3 and size is not None:
        diameter = round(diameter * 25.4, 2)

    shape = record.first('Contact Shape & Form')
    is_round = bool(diameter) or size is not None or shape == 'Round'

    if diameter:
        return 1, diameter

    blade = record.number('Mating Tab Width', to='mm')

    if blade:
        return int(is_round), blade

    if size in _CONTACT_SIZE_MM:
        return 1, _CONTACT_SIZE_MM[size]

    if is_round:
        return 1, None

    if shape is not None:
        return 0, None

    return None, None


@_check_types.do
def _read(record: _record.Record) -> dict[str, Any]:
    """
    Read the ``terminals`` fields from a TE record.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: Field values by name, maximum current in mA; ``None`` where TE did
              not say.
    :rtype: dict[str, Any]
    """

    kind = record.first('Terminal Type', 'Contact Type', 'Quick Disconnect Terminal Type')
    current = record.number('Contact Current Rating (Max)')
    seal = record.first('Terminal Seal Type')
    sealing = record.yes('Sealable')

    if seal is not None and seal != 'Unsealed':
        sealing = True

    if sealing is not None:
        sealing = int(sealing)

    if current:
        current = int(round(current * 1000))
    else:
        current = None

    cycles = record.number('Number of Mating Cycles', 'Mating Cycles')
    round_terminal, blade_size = _round_contact(record)

    return dict(
        **_common.identity(record),
        **_common.size(record),
        **_common.wire_size_range(record),
        model3d=record.model3d,
        plating=_common.plating(record.first('Terminal Plating Material', 'Contact Mating Area Plating Material',
                                             'Wire Contact Termination Area Plating Material')),
        gender=_common.gender(kind),
        cavity_lock=_common.cavity_lock(record.first('Primary Locking Feature',
                                                     'Contact Retention Type Within Housing')),
        sealing=sealing,
        round_terminal=round_terminal,
        blade_size=blade_size,
        mating_cycles=_common.whole(cycles),
        max_current_ma=current)


class TerminalReader(_scraper.PartReader):
    """
    Read TE records that belong in the ``terminals`` table.
    """

    table = 'terminals'

    @_check_types.do
    def read(self, record: dict) -> dict[str, Any]:
        """
        Read one record as a ``terminals`` part.

        :param record: TE's raw product record.
        :type record: dict

        :returns: Field values by name.
        :rtype: dict[str, Any]
        """

        return _read(_record.Record(record))
