# © 2025-2026 Kevin G. Schlosser

"""Global-DB classes for ``wire_conductors``.

The individual conductors inside a multi-conductor wire, one row per conductor. :class:`WireConductor` is a catalog row like
:class:`~.wire.Wire`, and it answers the same questions a ``Wire`` does (colour, stripe colour, size, ``od_mm``, resistance,
materials, weights ...), so code that is handed a wire's ``part`` works the same when the part is one conductor of a cable: a
placed cable's conductor (and the lead wires that come out of it) has this row as its ``part``. Anything it does not define
(manufacturer, part number, temperature ratings, derating ...) is the cable's own, through ``__getattr__``.

An edit made to a conductor is made to the catalog row, so it is global: every placed cable of that part changes with it.

A shielded cable has one more conductor, its shield, that has no row (the catalog describes real conductors only):
:class:`ShieldConductor` stands in for it with fixed defaults.

The table class caches them: a wire's WHOLE set of conductors is read in one query, by :meth:`WireConductorsTable.for_wire`,
which the wires table calls from its ``__getitem__`` as the wire is loaded, so by the time anything asks the wire for its
conductors they are already here. See :mod:`harness_designer.database.create_database.wire_conductors` for the schema.
"""

from typing import TYPE_CHECKING, Union as _Union
from typing import Iterable as _Iterable

from .bases import EntryBase, TableBase
from .mixins import ColorMixin, MaterialMixin
from .. import id_generator as _id_generator
from ...shapes import twisted_wire as _twisted_wire
from ... import utils as _utils
from ... import check_types as _check_types


if TYPE_CHECKING:
    from ..create_database import wire_conductors as _wire_conductors
    from . import bases as _glb_bases
    from . import color as _color
    from . import material as _material
    from . import plating as _plating
    from . import wire as _wire
    from ... import splash_screen as _splash_screen


def _schema() -> "_wire_conductors":
    """
    Return the ``wire_conductors`` schema module.

    It is imported when first needed: it brings in the schema of the wires,
    which the database package cannot do while its own modules are still
    being imported (the schema modules of the other global tables are
    imported the same late way).

    :returns: The schema module.
    :rtype: module
    """

    from ..create_database import wire_conductors

    return wire_conductors


SHIELD_RADIUS_FRACTION = 0.4
"""A shield's own size, as a fraction of the size a conductor has inside its cable."""


class _Column:
    """
    Descriptor for a property that is one column of the row.

    The value is read from the row cache of the table, written through to
    the database and announced to whatever is bound to the row.
    """

    def __init__(self, nullable: bool = False):
        """
        Create the descriptor.

        :param nullable: Whether the column may hold NULL; it is stored but not
                         used by the descriptor.
        :type nullable: bool
        """

        self._nullable = nullable
        self._name = ''

    def __set_name__(self, owner, name: str) -> None:
        """
        Take the column name from the attribute name.

        :param owner: Class the descriptor is defined on.
        :type owner: type

        :param name: Name of the attribute.
        :type name: str
        """

        self._name = name

    def __get__(self, instance, owner=None):
        """
        Return the column value of a row.

        :param instance: Row being read; ``None`` for access on the class.

        :param owner: Class the access went through.

        :returns: The stored value, or the descriptor itself on class access.
        """

        if instance is None:
            return self

        return instance._table.select(self._name, id=instance._db_id)[0][0]  # NOQA

    def __set__(self, instance, value) -> None:
        """
        Write the column of a row.

        Runs the callbacks bound to the column name.

        :param instance: Row being written.

        :param value: New column value.
        """

        instance._table.update(instance._db_id, **{self._name: value})  # NOQA
        instance._populate(self._name)  # NOQA


def _cross_section_radius(wire: "_wire.Wire", shield: bool = False) -> float:
    """
    Return the radius a conductor has in the cross section of its cable.

    The layout is that of ``shapes.twisted_wire``: half a pitch in a ribbon,
    otherwise a circle packed with the others. The shield's radius is
    ``SHIELD_RADIUS_FRACTION`` of that.

    :param wire: The cable's catalog wire.
    :type wire: :class:`~harness_designer.database.global_db.wire.Wire`

    :param shield: Whether the radius wanted is that of the shield.
    :type shield: bool

    :returns: Radius in millimeters.
    :rtype: float
    """

    count = len(wire.conductors)
    size = wire.trunk_size[0] or 1.0

    if wire.is_ribbon:
        radius = wire.ribbon_pitch_mm * 0.5
    elif count >= 2:
        radius = _twisted_wire.profile(count, size)[0][2]
    elif count == 1:
        radius = size * 0.3
    else:
        radius = size * 0.25

    return radius * SHIELD_RADIUS_FRACTION if shield else radius


class _WireApi:
    """
    What a conductor answers the way a wire does.

    Shared by a real conductor and the shield stand-in. The class that mixes
    it in has ``wire`` (the cable's catalog
    :class:`~harness_designer.database.global_db.wire.Wire`) and the
    conductor's own columns.
    """

    def __getattr__(self, name: str):
        """
        Return the cable's value for anything not defined here.

        This covers manufacturer, part number, temperature ratings, derating and
        the like.

        :param name: Name of the missing attribute.
        :type name: str

        :returns: The attribute of the cable's wire.

        :raises AttributeError: *name* is private, ``wire`` or ``wire_id``, or the
                                cable has no such attribute.
        """

        if name.startswith('_') or name in ('wire', 'wire_id'):
            raise AttributeError(name)

        return getattr(self.wire, name)

    # ------------------------------------------------------------------ what a conductor is
    @property
    def num_conductors(self) -> int:
        """
        Return the conductor count.

        :returns: Always 1.
        :rtype: int
        """

        return 1

    @property
    def shielded(self) -> bool:
        """
        Report whether it has a shield of its own.

        :returns: Always ``False``; the shield is a conductor of the cable.
        :rtype: bool
        """

        return False

    @property
    def tpi(self) -> float:
        """
        Return the twists per inch.

        :returns: Always 0.0; a conductor is not twisted on its own.
        :rtype: float
        """

        return 0.0

    @property
    def is_twisted(self) -> bool:
        """
        Report whether it is drawn twisted.

        :returns: Always ``False``.
        :rtype: bool
        """

        return False

    @property
    def is_cable(self) -> bool:
        """
        Report whether it is a cable.

        :returns: Always ``False``; a conductor is a wire.
        :rtype: bool
        """

        return False

    @property
    def is_ribbon(self) -> bool:
        """
        Report whether it is a ribbon.

        :returns: Always ``False``; a conductor is a wire.
        :rtype: bool
        """

        return False

    @property
    def cable_style(self):
        """
        Return the cable style.

        :returns: Always ``CableStyle.WIRE``.
        :rtype: :class:`~harness_designer.database.global_db.mixins.wire_conductor.CableStyle`
        """

        from .mixins import wire_conductor as _mixin  # NOQA -- avoid a cycle at import time

        return _mixin.CableStyle.WIRE

    @property
    def conductors(self) -> tuple:
        """
        Return the conductors inside this one.

        :returns: Always an empty tuple.
        :rtype: tuple
        """

        return ()

    @property
    def cable_part(self) -> "_wire.Wire":
        """
        Return the catalog wire of the cable.

        :returns: The cable's wire.
        :rtype: :class:`~harness_designer.database.global_db.wire.Wire`
        """

        return self.wire

    @property
    def trunk_size(self) -> tuple[float, float]:
        """
        Return the width and thickness it is drawn at.

        :returns: ``(od_mm, od_mm)``: it is round, at its own diameter.
        :rtype: tuple[float, float]
        """

        return self.od_mm, self.od_mm

    # ------------------------------------------------------------------ resistance and weight
    @property
    def resistance_1kft(self) -> float:
        """
        Return the resistance of 1000 ft.

        :returns: Ohms.
        :rtype: float
        """

        return self.resistance_1km * 0.3048

    @property
    def resistance_m(self) -> float:
        """
        Return the resistance of 1 m.

        :returns: Ohms.
        :rtype: float
        """

        return self.resistance_1km / 1000.0

    @property
    def resistance_ft(self) -> float:
        """
        Return the resistance of 1 ft.

        :returns: Ohms.
        :rtype: float
        """

        return self.resistance_1kft / 1000.0

    @property
    def _share(self) -> int:
        """
        Return how many conductors share the cable's weight.

        :returns: The conductor count, plus one for a shield, and at least 1.
        :rtype: int
        """

        wire = self.wire

        return max(1, len(wire.conductors) + (1 if wire.shielded else 0))

    @property
    def weight_1km(self) -> float:
        """
        Return the weight of 1 km.

        This conductor's equal share of the cable's weight.

        :returns: Grams.
        :rtype: float
        """

        return self.wire.weight_1km / self._share

    @property
    def weight_1kft(self) -> float:
        """
        Return the weight of 1000 ft.

        This conductor's equal share of the cable's weight.

        :returns: Pounds.
        :rtype: float
        """

        return self.wire.weight_1kft / self._share

    @property
    def weight_g_m(self) -> float:
        """
        Return the weight of 1 m.

        This conductor's equal share of the cable's weight.

        :returns: Grams.
        :rtype: float
        """

        return self.wire.weight_g_m / self._share

    @property
    def weight_g_ft(self) -> float:
        """
        Return the weight of 1 ft.

        This conductor's equal share of the cable's weight.

        :returns: Grams.
        :rtype: float
        """

        return self.wire.weight_g_ft / self._share

    @property
    def weight_lb_ft(self) -> float:
        """
        Return the weight of 1 ft in pounds.

        This conductor's equal share of the cable's weight.

        :returns: Pounds.
        :rtype: float
        """

        return self.wire.weight_lb_ft / self._share

    # ------------------------------------------------------------------ size (the same maths as Wire)
    @property
    def conductor_dia_in(self) -> float:
        """
        Return the diameter of the metal in inches.

        :returns: Inches.
        :rtype: float
        """

        return self.conductor_dia_mm / 25.4

    @property
    def size_in2(self) -> float:
        """
        Return the cross section of the metal in in².

        :returns: Square inches.
        :rtype: float
        """

        return _utils.mm2_to_in2(self.size_mm2, self.strands)

    @property
    def in2_symbol(self) -> str:
        """
        Return the unit symbol for square inches.

        :returns: ``'in²'``.
        :rtype: str
        """

        return 'in²'

    @property
    def mm2_symbol(self) -> str:
        """
        Return the unit symbol for square millimeters.

        :returns: ``'mm²'``.
        :rtype: str
        """

        return 'mm²'


class WireConductor(_WireApi, EntryBase, ColorMixin, MaterialMixin):
    """
    One conductor inside a multi-conductor wire.

    A ``wire_conductors`` row. It can stand wherever a
    :class:`~harness_designer.database.global_db.wire.Wire` is used as a
    part, and editing it edits the catalog.
    """

    _table: "WireConductorsTable" = None

    wire_id = _Column()
    """The cable's row in ``wires`` (this conductor belongs to it)."""

    idx = _Column()
    """The conductor's position within the cable; the first is ``0``."""

    resistance_1km = _Column()
    """The resistance per km of the conductor, in ohms."""

    @property
    @_check_types.do
    def id(self) -> bytes:
        """
        Return the row id.

        :returns: The same value as ``db_id``.
        :rtype: bytes
        """

        return self._db_id

    @property
    @_check_types.do
    def wire(self) -> "_wire.Wire":
        """
        Return the cable's catalog wire.

        :returns: The wire this conductor belongs to.
        :rtype: :class:`~harness_designer.database.global_db.wire.Wire`
        """

        return self._table.db.wires_table[self.wire_id]

    # ------------------------------------------------------------------ colours (``color`` is the mixin's)
    @property
    @_check_types.do
    def stripe_color_id(self) -> bytes:
        """
        Return the color id of the stripe.

        :returns: ``id_generator.NO_COLOR_UUID`` when it has none.
        :rtype: bytes
        """

        return self._table.select('stripe_color_id', id=self._db_id)[0][0]

    @stripe_color_id.setter
    @_check_types.do
    def stripe_color_id(self, value: bytes) -> None:
        """
        Set the color id of the stripe.

        Writes the column, which changes the catalog part, and runs the bound
        callbacks.

        :param value: Row id in the ``colors`` table.
        :type value: bytes
        """

        self._table.update(self._db_id, stripe_color_id=value)
        self._populate('stripe_color_id')

    @property
    @_check_types.do
    def has_stripe(self) -> bool:
        """
        Report whether the conductor has a stripe.

        :returns: ``True`` unless the stripe is "no color".
        :rtype: bool
        """

        return self.stripe_color_id != _id_generator.NO_COLOR_UUID.bytes

    @property
    @_check_types.do
    def stripe_color(self) -> _Union["_color.Color", None]:
        """
        Return the color of the stripe.

        :returns: The color row, or ``None`` for a conductor without a stripe.
        :rtype: :class:`~harness_designer.database.global_db.color.Color` | None
        """

        if not self.has_stripe:
            return None

        return self._table.db.colors_table[self.stripe_color_id]

    # ------------------------------------------------------------------ materials (``material`` is the mixin's: the insulation)
    @property
    @_check_types.do
    def core_material_id(self) -> bytes:
        """
        Return the core material id.

        :returns: Plating row id of the metal.
        :rtype: bytes
        """

        return self._table.select('core_material_id', id=self._db_id)[0][0]

    @core_material_id.setter
    @_check_types.do
    def core_material_id(self, value: bytes) -> None:
        """
        Set the core material id.

        Writes the column, which changes the catalog part, and runs the bound
        callbacks.

        :param value: Row id in the ``platings`` table.
        :type value: bytes
        """

        self._table.update(self._db_id, core_material_id=value)
        self._populate('core_material_id')

    @property
    @_check_types.do
    def core_material(self) -> "_plating.Plating":
        """
        Return the plating of the metal.

        :returns: The plating row.
        :rtype: :class:`~harness_designer.database.global_db.plating.Plating`
        """

        return self._table.db.platings_table[self.core_material_id]

    # ------------------------------------------------------------------ size
    @property
    @_check_types.do
    def strands(self) -> int:
        """
        Return the number of strands.

        :returns: The ``strands`` column.
        :rtype: int
        """

        return self._table.select('strands', id=self._db_id)[0][0]

    @strands.setter
    @_check_types.do
    def strands(self, value: int) -> None:
        """
        Set the number of strands.

        Writes the column, which changes the catalog part, and runs the bound
        callbacks.

        :param value: Strand count.
        :type value: int
        """

        self._table.update(self._db_id, strands=value)
        self._populate('strands')

    @property
    @_check_types.do
    def conductor_dia_mm(self) -> float:
        """
        Return the diameter of the metal.

        The stored diameter, else worked out from the cross section or AWG.

        :returns: Millimeters, 0.0 when no size is stored.
        :rtype: float
        """

        mm = self._table.select('wire_size_dia', id=self._db_id)[0][0]

        if mm is None:
            cross = self._table.select('wire_size_cross', id=self._db_id)[0][0]
            awg = self._table.select('wire_size_awg', id=self._db_id)[0][0]

            if cross is not None:
                mm = _utils.mm2_to_d_mm(cross, self.strands)
            elif awg is not None:
                mm = _utils.awg_to_d_mm(awg, self.strands)

        return 0.0 if mm is None else mm

    @conductor_dia_mm.setter
    @_check_types.do
    def conductor_dia_mm(self, value: float) -> None:
        """
        Set the diameter of the metal.

        The diameter, cross section and AWG columns are written together so the
        three ways of giving a size stay in step, as
        :class:`~harness_designer.database.global_db.wire.Wire` does. Runs the
        bound callbacks.

        :param value: Millimeters.
        :type value: float
        """

        # the three ways of giving a size are kept in step, as Wire does
        self._table.update(self._db_id, wire_size_dia=value, wire_size_awg=_utils.d_mm_to_awg(value, self.strands),
                           wire_size_cross=_utils.d_mm_to_mm2(value, self.strands))
        self._populate('conductor_dia_mm')

    @property
    @_check_types.do
    def size_mm2(self) -> float:
        """
        Return the cross section of the metal.

        The stored area, else worked out from the AWG or diameter.

        :returns: mm², 0.0 when no size is stored.
        :rtype: float
        """

        mm2 = self._table.select('wire_size_cross', id=self._db_id)[0][0]

        if mm2 is None:
            awg = self._table.select('wire_size_awg', id=self._db_id)[0][0]
            dia = self._table.select('wire_size_dia', id=self._db_id)[0][0]

            if awg is not None:
                mm2 = _utils.awg_to_mm2(awg, self.strands)
            elif dia is not None:
                mm2 = _utils.d_mm_to_mm2(dia, self.strands)

        return 0.0 if mm2 is None else mm2

    @size_mm2.setter
    @_check_types.do
    def size_mm2(self, value: float) -> None:
        """
        Set the cross section of the metal.

        The diameter, cross section and AWG columns are written together so the
        three ways of giving a size stay in step, as
        :class:`~harness_designer.database.global_db.wire.Wire` does. Runs the
        bound callbacks.

        :param value: mm².
        :type value: float
        """

        self._table.update(self._db_id, wire_size_cross=value, wire_size_awg=_utils.mm2_to_awg(value, self.strands),
                           wire_size_dia=_utils.mm2_to_d_mm(value, self.strands))
        self._populate('size_mm2')

    @property
    @_check_types.do
    def size_awg(self) -> _Union[int, None]:
        """
        Return the AWG size.

        The stored gauge, else worked out from the cross section or diameter.

        :returns: The gauge, or ``None`` when no size is stored.
        :rtype: int | None
        """

        awg = self._table.select('wire_size_awg', id=self._db_id)[0][0]

        if awg is None:
            cross = self._table.select('wire_size_cross', id=self._db_id)[0][0]
            dia = self._table.select('wire_size_dia', id=self._db_id)[0][0]

            if cross is not None:
                awg = _utils.mm2_to_awg(cross, self.strands)
            elif dia is not None:
                awg = _utils.d_mm_to_awg(dia, self.strands)

        return awg

    @size_awg.setter
    @_check_types.do
    def size_awg(self, value: int) -> None:
        """
        Set the AWG size.

        The diameter, cross section and AWG columns are written together so the
        three ways of giving a size stay in step, as
        :class:`~harness_designer.database.global_db.wire.Wire` does. Runs the
        bound callbacks.

        :param value: AWG gauge.
        :type value: int
        """

        self._table.update(self._db_id, wire_size_awg=value, wire_size_dia=_utils.awg_to_d_mm(value, self.strands),
                           wire_size_cross=_utils.awg_to_mm2(value, self.strands))
        self._populate('size_awg')

    @property
    @_check_types.do
    def od_mm(self) -> float:
        """
        Return the diameter over the insulation.

        The stored value or, when the catalog gave none (0), the size the
        conductor has in the cross section of its cable, so that it is drawn as
        thick as it is inside the cable.

        :returns: Millimeters.
        :rtype: float
        """

        od = self._table.select('od_mm', id=self._db_id)[0][0]

        return od if od else 2.0 * _cross_section_radius(self.wire)

    @od_mm.setter
    @_check_types.do
    def od_mm(self, value: float) -> None:
        """
        Set the diameter over the insulation.

        Writes the column, which changes the catalog part, and runs the bound
        callbacks.

        :param value: Millimeters.
        :type value: float
        """

        self._table.update(self._db_id, od_mm=value)
        self._populate('od_mm')

    @property
    @_check_types.do
    def stored_od_mm(self) -> float:
        """
        Return the diameter over the insulation as the catalog stores it.

        :attr:`od_mm` replaces a 0 with the size the conductor has in its cable.
        The cable's own size code reads this one, since :attr:`od_mm` would ask
        the cable.

        :returns: Millimeters, 0 when the catalog gave none.
        :rtype: float
        """

        return self._table.select('od_mm', id=self._db_id)[0][0]


class ShieldConductor(_WireApi):
    """
    Stand-in for the shield of a shielded cable.

    The shield has no ``wire_conductors`` row (the catalog describes real
    conductors only), so this serves as the ``part`` of the shield's placed
    row with fixed values. Read only. It has no color of its own ("no
    color": drawn as bare metal), is a fraction of a conductor's size, and
    has no resistance of its own.
    """

    def __init__(self, wire: "_wire.Wire"):
        """
        Create the stand-in for a cable.

        :param wire: The cable's catalog wire.
        :type wire: :class:`~harness_designer.database.global_db.wire.Wire`
        """

        self._wire = wire

    @property
    def wire(self) -> "_wire.Wire":
        """
        Return the cable's catalog wire.

        :returns: The wire this shield belongs to.
        :rtype: :class:`~harness_designer.database.global_db.wire.Wire`
        """

        return self._wire

    @property
    def id(self) -> None:
        """
        Return the row id.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @property
    def db_id(self) -> None:
        """
        Return the database id.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @property
    def wire_id(self) -> bytes:
        """
        Return the row id of the cable.

        :returns: Id in the ``wires`` table.
        :rtype: bytes
        """

        return self._wire.db_id

    @property
    def idx(self) -> int:
        """
        Return the shield's position in the cable.

        :returns: The conductor count: the shield is the last.
        :rtype: int
        """

        return len(self._wire.conductors)

    @property
    def _db(self):
        """
        Return the global database of the cable.

        :returns: The tables object of the cable's wire.
        :rtype: :class:`~harness_designer.database.global_db.bases.GLBTables`
        """

        return self._wire._table.db  # NOQA

    @property
    def color_id(self) -> bytes:
        """
        Return the color id.

        :returns: ``id_generator.NO_COLOR_UUID``.
        :rtype: bytes
        """

        return _id_generator.NO_COLOR_UUID.bytes

    @property
    def color(self) -> "_color.Color":
        """
        Return the color of the shield.

        :returns: The "no color" row.
        :rtype: :class:`~harness_designer.database.global_db.color.Color`
        """

        return self._db.colors_table[self.color_id]

    @property
    def stripe_color_id(self) -> bytes:
        """
        Return the color id of the stripe.

        :returns: "No color": there is no stripe.
        :rtype: bytes
        """

        return _id_generator.NO_COLOR_UUID.bytes

    @property
    def has_stripe(self) -> bool:
        """
        Report whether there is a stripe.

        :returns: Always ``False``.
        :rtype: bool
        """

        return False

    @property
    def stripe_color(self) -> None:
        """
        Return the color of the stripe.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @property
    def material_id(self) -> bytes:
        """
        Return the material id.

        :returns: The cable's own.
        :rtype: bytes
        """

        return self._wire.material_id

    @property
    def material(self) -> "_material.Material":
        """
        Return the material.

        :returns: The cable's own.
        :rtype: :class:`~harness_designer.database.global_db.material.Material`
        """

        return self._wire.material

    @property
    def core_material_id(self) -> bytes:
        """
        Return the core material id.

        :returns: The cable's own.
        :rtype: bytes
        """

        return self._wire.core_material_id

    @property
    def core_material(self) -> "_plating.Plating":
        """
        Return the core material.

        :returns: The cable's own.
        :rtype: :class:`~harness_designer.database.global_db.plating.Plating`
        """

        return self._wire.core_material

    @property
    def strands(self) -> int:
        """
        Return the number of strands.

        :returns: Always 1.
        :rtype: int
        """

        return 1

    @property
    def conductor_dia_mm(self) -> float:
        """
        Return the diameter of the metal.

        :returns: Always 0.0: it has no size of its own.
        :rtype: float
        """

        return 0.0

    @property
    def size_mm2(self) -> float:
        """
        Return the cross section of the metal.

        :returns: Always 0.0: it has no size of its own.
        :rtype: float
        """

        return 0.0

    @property
    def size_awg(self) -> None:
        """
        Return the AWG size.

        :returns: Always ``None``: it has no size of its own.
        :rtype: None
        """

        return None

    @property
    def od_mm(self) -> float:
        """
        Return the diameter the shield is drawn at.

        :returns: Millimeters: a fraction of a conductor's size in the cable.
        :rtype: float
        """

        return 2.0 * _cross_section_radius(self._wire, shield=True)

    @property
    def resistance_1km(self) -> float:
        """
        Return the resistance per kilometer.

        :returns: Always 0.0: it has no resistance of its own.
        :rtype: float
        """

        return 0.0


class WireConductorsTable(TableBase):
    """
    Table of the ``wire_conductors`` rows.

    It also holds the conductors of every wire that has been loaded.
    """

    __table_name__ = 'wire_conductors'

    @_check_types.do
    def __init__(self, db: "_glb_bases.GLBTables", table_names: list[str], splash: "_splash_screen.Splash",
                 load_database: bool):
        """
        Create the table if missing and index it by wire.

        The index lets a wire's rows be found without reading every row. The
        catalog may have been built by something that knows nothing of it, so it
        is asked for on every start.

        :param db: The global database tables.
        :type db: :class:`~harness_designer.database.global_db.bases.GLBTables`

        :param table_names: Tables the database already has.
        :type table_names: list[str]

        :param splash: Start-up splash screen.
        :type splash: :class:`~harness_designer.splash_screen.Splash`

        :param load_database: Whether the splash asked for the database to be
                              loaded.
        :type load_database: bool
        """

        # wire id -> that wire's conductors (empty when it has none), filled by for_wire
        self._by_wire: dict[bytes, tuple[WireConductor, ...]] = {}

        TableBase.__init__(self, db, table_names, splash, load_database)

        # the catalog may have been built by something that knows nothing of this index, so ask every start
        _schema().add_indexes(self)

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Report whether the ``wire_conductors`` table is missing columns.

        :returns: ``True`` when the existing table lacks a column of the current
                  schema, so :meth:`_update_table_in_db` has to run.
        :rtype: bool
        """

        return _schema().table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self, _: "_splash_screen.Splash") -> None:
        """
        Create the ``wire_conductors`` table from its schema definition.

        :param _: Start-up splash screen; not used.
        :type _: :class:`~harness_designer.splash_screen.Splash`
        """

        _schema().table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Add the columns the existing ``wire_conductors`` table is missing.
        """

        _schema().table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable[WireConductor]:
        """
        Iterate over every row of the table.

        The row ids are read with one query and each is wrapped as it is
        yielded.

        :returns: Yields one :class:`WireConductor` per row.
        :rtype: Iterable[:class:`WireConductor`]
        """

        for db_id in TableBase.__iter__(self):
            yield WireConductor(self, db_id)

    @_check_types.do
    def __getitem__(self, item: bytes) -> WireConductor:
        """
        Return the conductor with the given row id.

        :param item: Row id.
        :type item: bytes

        :returns: The row wrapper.
        :rtype: :class:`WireConductor`

        :raises KeyError: No row has that id.
        """

        if item in WireConductor or item in self:
            return WireConductor(self, item)

        raise KeyError(item)

    @_check_types.do
    def for_wire(self, wire_id: bytes) -> tuple[WireConductor, ...]:
        """
        Return a wire's conductors, first conductor first.

        Read from the database in one query the first time a wire is asked about
        (a wire with no conductor rows is remembered as having none, so it is
        not asked about again), then served from memory.

        :param wire_id: The wire's row id.
        :type wire_id: bytes

        :returns: The wire's conductors by ``idx``; empty for a single conductor
                  wire.
        :rtype: tuple[WireConductor, ...]
        """

        rows = self._by_wire.get(wire_id)

        if rows is None:
            self._con.execute(f'SELECT id FROM {self.__table_name__} WHERE wire_id = ? ORDER BY idx;', (wire_id,))

            rows = tuple(WireConductor(self, row[0]) for row in self._con.fetchall())
            self._by_wire[wire_id] = rows

        return rows

    @_check_types.do
    def forget(self, wire_id: bytes) -> None:
        """
        Drop a wire's conductors from memory.

        The next :meth:`for_wire` reads them again.

        :param wire_id: The wire's row id.
        :type wire_id: bytes
        """

        self._by_wire.pop(wire_id, None)

    @_check_types.do
    def insert(self, wire_id: bytes, idx: int, color_id: bytes, stripe_color_id: bytes, core_material_id: bytes,
               material_id: bytes, wire_size_dia: float | None = None, wire_size_cross: float | None = None,
               wire_size_awg: int | None = None, strands: int = 1, od_mm: float = 0.0,
               resistance_1km: float = 0.0) -> WireConductor:
        """
        Add one conductor to a wire.

        The wire's conductors held in memory are dropped and read again the next
        time they are asked for.

        :param wire_id: The cable the conductor sits in.
        :type wire_id: bytes

        :param idx: The conductor's position within the cable.
        :type idx: int

        :param color_id: Color of the conductor's insulation.
        :type color_id: bytes

        :param stripe_color_id: Color of its stripe;
                                ``id_generator.NO_COLOR_UUID`` for none.
        :type stripe_color_id: bytes

        :param core_material_id: Plating of the metal.
        :type core_material_id: bytes

        :param material_id: The insulation.
        :type material_id: bytes

        :param wire_size_dia: Diameter of the stranded metal in mm.
        :type wire_size_dia: float | None

        :param wire_size_cross: Cross section of the metal in mm².
        :type wire_size_cross: float | None

        :param wire_size_awg: AWG size.
        :type wire_size_awg: int | None

        :param strands: Number of strands.
        :type strands: int

        :param od_mm: Diameter over the conductor's insulation in mm.
        :type od_mm: float

        :param resistance_1km: Resistance per km of cable in ohms.
        :type resistance_1km: float

        :returns: The new row.
        :rtype: :class:`WireConductor`
        """

        db_id = TableBase.insert(
            self, wire_id=wire_id, idx=idx, color_id=color_id, stripe_color_id=stripe_color_id,
            core_material_id=core_material_id, material_id=material_id, wire_size_dia=wire_size_dia,
            wire_size_cross=wire_size_cross, wire_size_awg=wire_size_awg, strands=strands, od_mm=od_mm,
            resistance_1km=resistance_1km)

        self.forget(wire_id)

        return self[db_id]
