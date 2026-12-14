# © 2025-2026 Kevin G. Schlosser

"""Which catalog table a TE product belongs in.

TE's category alone is not enough (one category holds several kinds of part), so
a product is placed by its category and its own features. Unlike the catalog
builder (``harness_designer_database``, ``scrapers/te/te_classify.py``) nothing
is left out for being a board level part: the user asked for this one part.
"""

from harness_designer import check_types as _check_types
from . import record as _record


_CONNECTORS = {
    'Automotive Housings', 'Data Connectivity Housings', 'Crimp Terminal Housings', 'Standard Rectangular Connectors',
    'Standard Circular Connectors', 'D-Shaped Connectors', 'Circular Power Connectors', 'Coax Connectors',
    'Ribbon Cable Connectors', 'Rectangular Connector Hoods & Bases', 'Automotive Headers',
    'Data Connectivity Headers', 'PCB Headers & Receptacles', 'RJ45 Connectors', 'USB Connectors',
    'Internal I/O Connectors', 'Industrial Mini I/O Connectors', 'Busbar Connectors', 'Rectangular Contact Inserts',
}

_CATEGORIES = {
    'Automotive Terminals': 'terminals', 'Connector Contacts': 'terminals', 'RF Contacts': 'terminals',
    'Ring Terminals': 'terminals', 'Spade Terminals': 'terminals', 'Quick Disconnects': 'terminals',
    'Crimp Wire Pins, Tabs & Ferrules': 'terminals', 'Magnet Wire Terminals': 'terminals',
    'Power Terminals': 'terminals', 'Special Purpose Terminals': 'terminals', 'Foil Terminals': 'terminals',
    'Knife Disconnects': 'terminals', 'PCB Terminals': 'terminals', 'Junction Contacts': 'terminals',
    'Splices': 'splices', 'Junction Splices': 'splices', 'Cable-to-Cable Splicing': 'splices',
    'Wedge Connectors': 'splices', 'Joints & Splices': 'splices',
    'Connector Seals & Cavity Plugs': 'seals', 'Cable Entry Seals': 'seals',
    'Automotive Connector Caps & Covers': 'covers', 'Connector Caps & Covers': 'covers',
    'Connector Backshells': 'covers', 'Heat Shrink Caps': 'covers',
    'Heat Shrink Boots': 'boots', 'EMI Shielded Boots': 'boots', 'Connector Strain Relief': 'boots',
    'Insulation Boots & Sleeves': 'boots',
    'Twisted Pair Cable': 'wires', 'Hook Up Wire': 'wires', 'Power Cable': 'wires',
    'High Speed Digital & Data Cable': 'wires', 'Sensor Cable': 'wires', 'Primary Wire': 'wires',
    'Multicore Cable': 'wires', 'Ribbon & Flat Cable': 'wires',
    'Connector Hardware': 'accessories', 'Other Automotive Connector Accessories': 'accessories',
    'Automotive Connector EMC Shielding': 'accessories', 'Cable Ties': 'accessories',
    'Cable Tie Mounts & Accessories': 'accessories',
    'Heat Shrink Tubing': 'bundle_covers',
}

_LOCKS = 'Automotive Connector Locks & Position Assurance'
_TPA_TYPES = ('TPA (Terminal Position Assurance)', 'Secondary Lock', 'Retainer', 'Double Lock Plate')
_CPA_TYPES = ('CPA (Connector Position Assurance)', 'Latch Arm')


@_check_types.do
def table_of(record: _record.Record) -> str | None:
    """
    Return the catalog table a TE product belongs in.

    The category decides for most products; for a few categories one of the
    product's own features decides between tables.

    :param record: The TE product record.
    :type record: :class:`~harness_designer.plugins.plugins.te_parts.record.Record`

    :returns: The table name, or ``None`` when TE's data does not say.
    :rtype: str | None
    """

    category = record.category

    if category == _LOCKS:
        kind = record.first('Connector & Contact Retention Accessory Type')

        if kind in _TPA_TYPES:
            return 'tpa_locks'

        if kind in _CPA_TYPES:
            return 'cpa_locks'

        return 'accessories'

    if category == 'SolderSleeve Shield Terminators':
        if record.first('Interconnect Device Splice Type') == 'SolderSleeve':
            return 'splices'

        return 'terminals'

    if category == 'Compression Connectors':
        if record.first('Compression Connector Product Type') in ('Splice', 'Sleeve', 'Branch Connector'):
            return 'splices'

        return 'terminals'

    if category == 'Power Cable Terminations':
        cores = record.span('Number of Cores')

        if cores is not None and cores[1] >= 2:
            return 'housings'

        return 'terminals'

    if category in _CONNECTORS:
        # a cap is a cover whatever the category says
        if record.first('Connector & Housing Type') == 'Cap':
            return 'covers'

        if record.first('Hood & Base Connector Product Type') in ('Hood', 'Cover'):
            return 'covers'

        return 'housings'

    return _CATEGORIES.get(category)
