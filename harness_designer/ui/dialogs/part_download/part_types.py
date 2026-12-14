# © 2025-2026 Kevin G. Schlosser

"""The part types the dialog can add, and the fields of each.

A field's ``name`` is the parameter name of the table's ``add_<part>`` function
(``database/create_database``), and its ``default`` is that function's default:
``None`` means there is none, so an empty field is shown as missing.
Keep the two together when a column is added.
"""

from typing import Any
from collections.abc import Callable

import dataclasses

# transition_branches comes before wires: transitions and transition_branches only import cleanly in this order
from ....database.create_database import transition_branches as _transition_branches  # NOQA: F401
from ....database.create_database import housings as _housings
from ....database.create_database import terminals as _terminals
from ....database.create_database import seals as _seals
from ....database.create_database import covers as _covers
from ....database.create_database import boots as _boots
from ....database.create_database import tpa_locks as _tpa_locks
from ....database.create_database import cpa_locks as _cpa_locks
from ....database.create_database import splices as _splices
from ....database.create_database import bundle_covers as _bundle_covers
from ....database.create_database import accessories as _accessories
from ....database.create_database import wires as _wires


# the kinds of field
TEXT = 'text'
INT = 'int'
FLOAT = 'float'
BOOL = 'bool'
CHOICE = 'choice'
URL = 'url'
TEMPERATURE = 'temperature'
FLOAT_LIST = 'float_list'
INT_LIST = 'int_list'
TEXT_LIST = 'text_list'


@dataclasses.dataclass(frozen=True)
class FieldSpec:
    """
    Description of one field of a part type.

    * name: Parameter name in the table's ``add_<part>`` function.
    * label: Caption shown to the user.
    * tab: Tab the field is on.
    * kind: One of the field kinds, ``TEXT``, ``INT`` and so on.
    * default: The add function's default, ``None`` when there is none.
    * unit: Unit shown after the editor.
    * lookup: Lookup table a ``CHOICE`` field's values come from.
    * column: Column of the lookup table that holds the values.
    * open_choice: A ``CHOICE`` field that accepts a value the lookup table does
                   not have yet.
    * required: The part cannot be added without a value.
    """

    name: str
    label: str
    tab: str
    kind: str
    default: Any = None
    unit: str = ''
    #: the lookup table a ``CHOICE`` field's values come from
    lookup: str = ''
    column: str = 'name'
    #: a ``CHOICE`` field that accepts a value the lookup table does not have yet
    open_choice: bool = True
    required: bool = False


@dataclasses.dataclass(frozen=True)
class PartType:
    """
    Description of one kind of part that can be added.

    * table: Catalog table name.
    * label: Name shown to the user.
    * add: The function that adds a part to the table.
    * fields: The :class:`FieldSpec` of every field.
    """

    table: str
    label: str
    add: Callable
    fields: tuple[FieldSpec, ...]


_GENERAL = 'General'
_SPECS = 'Specifications'
_SIZE = 'Dimensions'
_WIRE = 'Wire Size'
_TEMP = 'Temperature'
_FILES = 'Resources'
_COMPAT = 'Compatible Parts'


def _choice(name: str, label: str, lookup: str, tab: str = _SPECS, open_choice: bool = True,
            default: str | None = None, column: str = 'name') -> FieldSpec:
    """
    Create a choice field.

    :param name: Parameter name of the field.
    :type name: str

    :param label: Caption of the field.
    :type label: str

    :param lookup: Lookup table holding the choices.
    :type lookup: str

    :param tab: Tab the field is on.
    :type tab: str

    :param open_choice: Whether values outside the lookup table are accepted.
    :type open_choice: bool

    :param default: Default value.
    :type default: str | None

    :param column: Column of the lookup table holding the values.
    :type column: str

    :returns: The field description.
    :rtype: FieldSpec
    """

    return FieldSpec(name, label, tab, CHOICE, default=default, lookup=lookup, column=column,
                     open_choice=open_choice)


def _mm(name: str, label: str, tab: str = _SIZE) -> FieldSpec:
    """
    Create a millimetre field with a default of zero.

    :param name: Parameter name of the field.
    :type name: str

    :param label: Caption of the field.
    :type label: str

    :param tab: Tab the field is on.
    :type tab: str

    :returns: The field description.
    :rtype: FieldSpec
    """

    return FieldSpec(name, label, tab, FLOAT, default=0.0, unit='mm')


def _compat(name: str, label: str) -> FieldSpec:
    """
    Create a compatible parts list field.

    :param name: Parameter name of the field.
    :type name: str

    :param label: Caption of the field.
    :type label: str

    :returns: The field description.
    :rtype: FieldSpec
    """

    return FieldSpec(name, label, _COMPAT, TEXT_LIST, default=())


def _color(default: str | None = None, name: str = 'color', label: str = 'Color') -> FieldSpec:
    """
    Create a color field that only takes colors from the lookup table.

    :param default: Default color name.
    :type default: str | None

    :param name: Parameter name of the field.
    :type name: str

    :param label: Caption of the field.
    :type label: str

    :returns: The field description.
    :rtype: FieldSpec
    """

    return _choice(name, label, 'colors', tab=_GENERAL, open_choice=False, default=default)


_IDENTITY = (
    FieldSpec('part_number', 'Part Number', _GENERAL, TEXT, required=True),
    FieldSpec('mfg', 'Manufacturer', _GENERAL, CHOICE, lookup='manufacturers', required=True),
    FieldSpec('description', 'Description', _GENERAL, TEXT),
    _choice('family', 'Family', 'families', tab=_GENERAL),
    _choice('series', 'Series', 'series', tab=_GENERAL),
)

_TEMPERATURES = (
    FieldSpec('min_temp', 'Minimum Temperature', _TEMP, TEMPERATURE, unit='°C'),
    FieldSpec('max_temp', 'Maximum Temperature', _TEMP, TEMPERATURE, unit='°C'),
)

_DOCUMENTS = (
    FieldSpec('image', 'Image', _FILES, URL),
    FieldSpec('datasheet', 'Datasheet', _FILES, URL),
    FieldSpec('cad', 'CAD Drawing', _FILES, URL),
)

_MODEL = (FieldSpec('model3d', '3D Model', _FILES, URL),)

_SIZES = (
    _mm('length', 'Length'),
    _mm('width', 'Width'),
    _mm('height', 'Height'),
    FieldSpec('weight', 'Weight', _SIZE, FLOAT, default=0.0, unit='g'),
)

_WIRE_SIZES = (
    FieldSpec('wire_size_awg_min', 'Smallest Wire (AWG number)', _WIRE, INT, unit='AWG'),
    FieldSpec('wire_size_awg_max', 'Largest Wire (AWG number)', _WIRE, INT, unit='AWG'),
    FieldSpec('wire_size_dia_min', 'Minimum Diameter', _WIRE, FLOAT, unit='mm'),
    FieldSpec('wire_size_dia_max', 'Maximum Diameter', _WIRE, FLOAT, unit='mm'),
    FieldSpec('wire_size_cross_min', 'Minimum Cross Section', _WIRE, FLOAT, unit='mm²'),
    FieldSpec('wire_size_cross_max', 'Maximum Cross Section', _WIRE, FLOAT, unit='mm²'),
)

_GENDER = _choice('gender', 'Gender', 'genders')
_CAVITY_LOCK = _choice('cavity_lock', 'Cavity Lock', 'cavity_locks')
_DIRECTION = _choice('direction', 'Direction', 'directions')
_MATERIAL = _choice('material', 'Material', 'materials')


PART_TYPES: dict[str, PartType] = {part_type.table: part_type for part_type in (
    PartType('housings', 'Housing', _housings.add_housing, _IDENTITY + (
        _color(),
        _GENDER,
        _DIRECTION,
        _CAVITY_LOCK,
        FieldSpec('num_pins', 'Cavity Count', _SPECS, INT, default=0),
        FieldSpec('rows', 'Rows', _SPECS, INT, default=0),
        _mm('centerline', 'Centerline (Pitch)', _SPECS),
        FieldSpec('terminal_sizes', 'Terminal Sizes', _SPECS, FLOAT_LIST, default=(), unit='mm'),
        FieldSpec('terminal_size_counts', 'Cavities per Terminal Size', _SPECS, INT_LIST, default=()),
        FieldSpec('sealing', 'Sealable', _SPECS, BOOL, default=0),
        _choice('seal_type', 'Seal Type', 'seal_types'),
        _choice('ip_rating', 'IP Rating', 'ip_ratings', open_choice=False, default='IP00'),
        _choice('cpa_lock_type', 'CPA Lock Type', 'cpa_lock_types', open_choice=False),
    ) + _SIZES + _TEMPERATURES + _DOCUMENTS + _MODEL + (
        _compat('compat_terminals', 'Terminals'),
        _compat('compat_seals', 'Seals'),
        _compat('compat_covers', 'Covers'),
        _compat('compat_tpas', 'TPA Locks'),
        _compat('compat_cpas', 'CPA Locks'),
        _compat('compat_boots', 'Boots'),
        _compat('compat_housings', 'Mating Housings'),
    )),

    PartType('terminals', 'Terminal', _terminals.add_terminal, _IDENTITY + (
        _color(),
        _GENDER,
        _CAVITY_LOCK,
        _choice('plating', 'Plating', 'platings', column='symbol'),
        FieldSpec('round_terminal', 'Round (Pin / Socket)', _SPECS, BOOL, default=0),
        _mm('blade_size', 'Blade / Pin Size', _SPECS),
        FieldSpec('sealing', 'Sealable', _SPECS, BOOL, default=0),
        FieldSpec('max_current_ma', 'Maximum Current', _SPECS, INT, default=0, unit='mA'),
        FieldSpec('resistance', 'Resistance', _SPECS, FLOAT, default=0.0, unit='Ω'),
        FieldSpec('mating_cycles', 'Mating Cycles', _SPECS, INT, default=0),
        FieldSpec('max_vibration_g', 'Maximum Vibration', _SPECS, INT, default=0, unit='g'),
    ) + _WIRE_SIZES + _SIZES + _TEMPERATURES + _DOCUMENTS + _MODEL + (
        _compat('compat_housings', 'Housings'),
        _compat('compat_seals', 'Seals'),
    )),

    PartType('seals', 'Seal', _seals.add_seal, _IDENTITY + (
        _color('Dark Gray'),
        # the seals table does not take a seal without a type
        FieldSpec('type', 'Seal Type', _SPECS, CHOICE, lookup='seal_types', required=True),
        FieldSpec('hardness','Hardness (Shore A)', _SPECS, INT, default=-1),
        FieldSpec('lubricant', 'Lubricant', _SPECS, TEXT, default=''),
        _mm('o_dia', 'Outside Diameter'),
        _mm('i_dia', 'Inside Diameter'),
    ) + _WIRE_SIZES + _SIZES + _TEMPERATURES + _DOCUMENTS + _MODEL + (
        _compat('compat_housings', 'Housings'),
        _compat('compat_terminals', 'Terminals'),
    )),

    PartType('covers', 'Cover', _covers.add_cover, _IDENTITY + (
        _color(),
        _DIRECTION,
        FieldSpec('pins', 'Cavity Count', _SPECS, INT, default=0),
    ) + _SIZES + _TEMPERATURES + _DOCUMENTS + _MODEL + (
        _compat('compat_housings', 'Housings'),
    )),

    PartType('boots', 'Boot', _boots.add_boot, _IDENTITY + (
        _color(),
        _MATERIAL,
        _DIRECTION,
        _choice('protection', 'Protection', 'protections', open_choice=False),
        _mm('min_dia', 'Minimum Cable Diameter'),
        _mm('max_dia', 'Maximum Cable Diameter'),
    ) + _SIZES + _TEMPERATURES + _DOCUMENTS + _MODEL + (
        _compat('compat_housings', 'Housings'),
    )),

    PartType('tpa_locks', 'TPA Lock', _tpa_locks.add_tpa_lock, _IDENTITY + (
        _color(),
        FieldSpec('lock_type', 'Lock Type', _SPECS, TEXT, default=''),
        FieldSpec('pins', 'Cavity Count', _SPECS, INT, default=0),
        _mm('terminal_size', 'Terminal Size', _SPECS),
    ) + _SIZES + _TEMPERATURES + _DOCUMENTS + _MODEL + (
        _compat('compat_housings', 'Housings'),
    )),

    PartType('cpa_locks', 'CPA Lock', _cpa_locks.add_cpa_lock, _IDENTITY + (
        _color(),
        _choice('type', 'Lock Type', 'cpa_lock_types', open_choice=False),
        FieldSpec('pins', 'Cavity Count', _SPECS, INT, default=0),
        _mm('terminal_size', 'Terminal Size', _SPECS),
    ) + _SIZES + _TEMPERATURES + _DOCUMENTS + _MODEL + (
        _compat('compat_housings', 'Housings'),
    )),

    PartType('splices', 'Splice', _splices.add_splice, _IDENTITY + (
        _color(),
        _choice('type', 'Splice Type', 'splice_types', open_choice=False),
        _MATERIAL,
        _choice('plating', 'Plating', 'platings', column='symbol'),
        FieldSpec('num_wires', 'Number of Wires', _SPECS, INT),
        FieldSpec('resistance', 'Resistance', _SPECS, FLOAT, default=0.0, unit='Ω'),
        _mm('min_dia', 'Minimum Diameter'),
        _mm('max_dia', 'Maximum Diameter'),
        _mm('length', 'Length'),
        FieldSpec('weight', 'Weight', _SIZE, FLOAT, default=0.0, unit='g'),
    ) + _WIRE_SIZES + _TEMPERATURES + _DOCUMENTS + _MODEL),

    PartType('bundle_covers', 'Bundle Cover', _bundle_covers.add_bundle_cover, _IDENTITY + (
        _color(),
        _MATERIAL,
        _choice('protection', 'Protection', 'protections', open_choice=False),
        FieldSpec('rigidity', 'Rigidity', _SPECS, TEXT, default=''),
        FieldSpec('shrink_ratio', 'Shrink Ratio', _SPECS, TEXT, default=''),
        FieldSpec('wall', 'Wall Type', _SPECS, TEXT, default=''),
        _mm('min_dia', 'Minimum (Recovered) Diameter'),
        _mm('max_dia', 'Maximum (Expanded) Diameter'),
        FieldSpec('weight', 'Weight', _SIZE, FLOAT, default=0.0, unit='g'),
        FieldSpec('shrink_temp', 'Shrink Temperature', _TEMP, TEMPERATURE, unit='°C'),
    ) + _TEMPERATURES + _DOCUMENTS),

    PartType('accessories', 'Accessory', _accessories.add_accessory, _IDENTITY + (
        _color('Dark Gray'),
        _MATERIAL,
    ) + _SIZES + _DOCUMENTS + _MODEL),

    PartType('wires', 'Wire', _wires.add_wire, _IDENTITY + (
        _color(),
        _color(name='stripe_color', label='Stripe Color'),
        _MATERIAL,
        _choice('core_material', 'Core Material', 'platings', column='symbol'),
        _choice('wire_type', 'Wire Type', 'wire_types', open_choice=False),
        FieldSpec('num_conductors', 'Conductors', _SPECS, INT, default=1),
        FieldSpec('shielded', 'Shielded', _SPECS, BOOL, default=0),
        FieldSpec('tpi', 'Twists per Inch', _SPECS, FLOAT, default=0.0),
        FieldSpec('strands', 'Strands', _SPECS, INT, default=1),
        FieldSpec('volts', 'Voltage', _SPECS, FLOAT, default=0.0, unit='V'),
        FieldSpec('resistance_1km', 'Resistance per km', _SPECS, FLOAT, default=0.0, unit='Ω'),
        FieldSpec('weight_1km', 'Weight per km', _SIZE, FLOAT, default=0.0, unit='g'),
        _mm('od_mm', 'Outside Diameter'),
        FieldSpec('wire_size_awg', 'AWG', _WIRE, INT, unit='AWG'),
        FieldSpec('wire_size_dia', 'Conductor Diameter', _WIRE, FLOAT, unit='mm'),
        FieldSpec('wire_size_cross', 'Cross Section', _WIRE, FLOAT, unit='mm²'),
    ) + _TEMPERATURES + _DOCUMENTS),
)}


#: the compatible-parts field of a part of the first table that a related part of the second table belongs in
COMPATIBLE: dict[str, dict[str, str]] = {
    'housings': {'terminals': 'compat_terminals', 'seals': 'compat_seals', 'covers': 'compat_covers',
                 'tpa_locks': 'compat_tpas', 'cpa_locks': 'compat_cpas', 'boots': 'compat_boots',
                 'housings': 'compat_housings'},
    'terminals': {'housings': 'compat_housings', 'seals': 'compat_seals'},
    'seals': {'housings': 'compat_housings', 'terminals': 'compat_terminals'},
    'covers': {'housings': 'compat_housings'},
    'boots': {'housings': 'compat_housings'},
    'tpa_locks': {'housings': 'compat_housings'},
    'cpa_locks': {'housings': 'compat_housings'},
}
