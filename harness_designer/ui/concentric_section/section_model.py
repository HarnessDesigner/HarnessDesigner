# © 2025-2026 Kevin G. Schlosser

"""
Plain-data description of a bundle cross-section for the concentric widget.

Nothing here touches the database or Qt, so the layout code that works out
where each wire sits can build these objects headlessly. All lengths are
millimetres. The cross-section's origin is the bundle axis and +y points DOWN
(screen orientation).

One :class:`CableSpec` is one wire as the user sees it: a single insulated
conductor, a twisted group of conductors with no jacket, a jacketed
multi-conductor cable (with or without a shield), or a coax (one conductor
whose insulation is the dielectric, plus a shield and a jacket). A cable is
always moved as ONE unit: the conductors inside it keep their places relative
to the cable's centre.
"""

import math
import random

from . import packing as _packing
from ... import check_types as _check_types


# The default fill colour between a jacket / shield and the conductors inside it.
DEFAULT_CORE_RGB = (52, 52, 52)

# What each conductor metal looks like in section. Tinned and silver-plated
# copper look silvery, so the plating sets the colour; bare copper is copper.
_CONDUCTOR_RGB: dict[str, tuple[int, int, int]] = {
    'copper': (184, 115, 51),
    'tin': (176, 182, 188),
    'silver': (232, 232, 238),
    'nickel': (150, 154, 150),
    'gold': (214, 174, 56),
    'aluminum': (206, 210, 214),
}

_CONDUCTOR_SYMBOLS: dict[str, str] = {
    'cu': 'copper', 'sn': 'tin', 'ag': 'silver', 'ni': 'nickel', 'au': 'gold',
    'al': 'aluminum', 'aluminium': 'aluminum',
}


@_check_types.do
def conductor_rgb(material: str) -> tuple[int, int, int]:
    """
    The fill colour for a conductor material or plating name.

    A conductor is bare copper unless the name says otherwise, so a plating over
    copper ("tin", "silver plated copper", "Ni") picks the plating's colour and
    anything else is copper.

    :param material: The conductor's material or plating name or symbol.
    :type material: str

    :returns: ``(r, g, b)``.
    :rtype: tuple[int, int, int]
    """

    name = material.strip().lower()

    if name in _CONDUCTOR_SYMBOLS:
        return _CONDUCTOR_RGB[_CONDUCTOR_SYMBOLS[name]]

    for key in ('silver', 'tin', 'nickel', 'gold'):
        if key in name:
            return _CONDUCTOR_RGB[key]

    if 'alumin' in name:
        return _CONDUCTOR_RGB['aluminum']

    return _CONDUCTOR_RGB['copper']


@_check_types.do
def stripe_angle_for(key: str | bytes, index: int = 0) -> float:
    """
    Where a stripe sits around a conductor, in degrees.

    "Random", but stable: seeded by the wire's key (and the conductor's index), so
    the same wire is drawn with its stripe in the same place every time instead of
    jumping on each repaint.

    :param key: The wire's key.
    :type key: str or bytes

    :param index: Which conductor of the cable.
    :type index: int

    :returns: An angle in ``[0, 360)``.
    :rtype: float
    """

    return random.Random(repr((key, index))).uniform(0.0, 360.0)


@_check_types.do
def helix_length_mm(run_length_mm: float, helix_radius_mm: float, lay_length_mm: float) -> float:
    """
    The length of a wire that follows a helix around the bundle axis.

    The same helix formula the wire service loop uses
    (``sqrt((2 pi R turns) ** 2 + height ** 2)``), with
    ``turns = run / lay length`` and R the distance of the wire's centre from the
    axis. A lay length of 0 means the wire is not twisted (a straight core wire),
    so it is just the run.

    :param run_length_mm: The straight length of bundle the wire runs through.
    :type run_length_mm: float

    :param helix_radius_mm: The wire centre's distance from the bundle axis.
    :type helix_radius_mm: float

    :param lay_length_mm: The layer's lay length (one full turn), or 0.0.
    :type lay_length_mm: float

    :returns: The wire's length, in mm.
    :rtype: float
    """

    if lay_length_mm <= 0.0:
        return run_length_mm

    turns = run_length_mm / lay_length_mm
    around = 2.0 * math.pi * helix_radius_mm * turns
    return math.sqrt(around * around + run_length_mm * run_length_mm)


class ConductorSpec:
    """
    One insulated conductor, drawn like a single-conductor wire.

    It is the insulation disc (``od_mm`` across, the primary colour), an optional
    stripe cross-section on it, and the conductor disc (``conductor_dia_mm``
    across, the metal's colour) in the middle.

    Public attributes:

    * conductor_dia_mm: Diameter of the metal.
    * od_mm: Diameter over the insulation.
    * conductor_rgb: Colour of the metal.
    * insulation_rgb: Colour of the insulation.
    * stripe_rgb: Stripe colour, or ``None``.
    * stripe_angle_deg: Where the stripe sits, degrees.
    """

    @_check_types.do
    def __init__(self, conductor_dia_mm: float, od_mm: float, conductor_rgb: tuple[int, int, int],
                 insulation_rgb: tuple[int, int, int], stripe_rgb: tuple[int, int, int] | None = None,
                 stripe_angle_deg: float = 0.0):
        """
        Store the conductor's dimensions and colours.

        :param conductor_dia_mm: Diameter of the metal.
        :type conductor_dia_mm: float

        :param od_mm: Diameter over the insulation.
        :type od_mm: float

        :param conductor_rgb: Colour of the metal.
        :type conductor_rgb: tuple[int, int, int]

        :param insulation_rgb: Colour of the insulation.
        :type insulation_rgb: tuple[int, int, int]

        :param stripe_rgb: Stripe colour, or ``None``.
        :type stripe_rgb: tuple[int, int, int] or None

        :param stripe_angle_deg: Where the stripe sits, degrees.
        :type stripe_angle_deg: float
        """

        self.conductor_dia_mm = conductor_dia_mm
        self.od_mm = od_mm
        self.conductor_rgb = conductor_rgb
        self.insulation_rgb = insulation_rgb
        self.stripe_rgb = stripe_rgb
        self.stripe_angle_deg = stripe_angle_deg

    @property
    @_check_types.do
    def radius_mm(self) -> float:
        """
        The insulation's outer radius.

        :returns: Radius in mm.
        :rtype: float
        """

        return self.od_mm / 2.0

    @property
    @_check_types.do
    def conductor_radius_mm(self) -> float:
        """
        The metal conductor's radius.

        :returns: Radius in mm.
        :rtype: float
        """

        return self.conductor_dia_mm / 2.0


class ShieldSpec:
    """
    A shield (braid or foil) ring around the conductors.

    Public attributes:

    * thickness_mm: Thickness of the ring.
    * rgb: Colour of the ring.
    """

    @_check_types.do
    def __init__(self, thickness_mm: float, rgb: tuple[int, int, int] = (190, 192, 196)):
        """
        Store the shield's thickness and colour.

        :param thickness_mm: Thickness of the ring.
        :type thickness_mm: float

        :param rgb: Colour of the ring.
        :type rgb: tuple[int, int, int]
        """

        self.thickness_mm = thickness_mm
        self.rgb = rgb


class JacketSpec:
    """
    An outer jacket (the outer insulation of a coax) around everything.

    Public attributes:

    * thickness_mm: Thickness of the jacket.
    * rgb: Colour of the jacket.
    """

    @_check_types.do
    def __init__(self, thickness_mm: float, rgb: tuple[int, int, int] = (30, 30, 30)):
        """
        Store the jacket's thickness and colour.

        :param thickness_mm: Thickness of the jacket.
        :type thickness_mm: float

        :param rgb: Colour of the jacket.
        :type rgb: tuple[int, int, int]
        """

        self.thickness_mm = thickness_mm
        self.rgb = rgb


class CableSpec:
    """
    One wire, moved as a unit.

    It is built from its conductors plus an optional shield and an optional jacket
    (see the module docstring for the four shapes); the conductors are packed as
    tightly as possible inside as near a circle as possible
    (:func:`~harness_designer.ui.concentric_section.packing.pack_circles`).

    Public attributes:

    * key: The wire's key.
    * conductors: Tuple of :class:`ConductorSpec`.
    * shield: The :class:`ShieldSpec`, or ``None``.
    * jacket: The :class:`JacketSpec`, or ``None``.
    * core_rgb: Fill colour between shield or jacket and conductors.
    """

    @_check_types.do
    def __init__(self, key: str | bytes, conductors: list[ConductorSpec] | tuple[ConductorSpec, ...],
                 shield: ShieldSpec | None = None, jacket: JacketSpec | None = None,
                 core_rgb: tuple[int, int, int] = DEFAULT_CORE_RGB):
        """
        Pack the conductors and work out the cable's radius.

        :param key: The wire's key.
        :type key: str or bytes

        :param conductors: The insulated conductors.
        :type conductors: list[:class:`ConductorSpec`] or tuple[:class:`ConductorSpec`, ...]

        :param shield: The shield, or ``None``.
        :type shield: :class:`ShieldSpec` or None

        :param jacket: The jacket, or ``None``.
        :type jacket: :class:`JacketSpec` or None

        :param core_rgb: Fill colour between shield or jacket and conductors.
        :type core_rgb: tuple[int, int, int]
        """

        self.key = key
        self.conductors = tuple(conductors)
        self.shield = shield
        self.jacket = jacket
        self.core_rgb = core_rgb

        radii = tuple([conductor.radius_mm for conductor in self.conductors])
        centers, core_radius = _packing.pack_circles(radii)

        self._centers = centers
        self._core_radius_mm = core_radius

        radius = core_radius
        if shield is not None:
            radius += shield.thickness_mm

        if jacket is not None:
            radius += jacket.thickness_mm

        self._radius_mm = radius

    @classmethod
    @_check_types.do
    def fit_to_od(cls, key: str | bytes, count: int, od_mm: float, conductor_dia_mm: float,
                  conductor_rgb: tuple[int, int, int], insulation_rgb: tuple[int, int, int],
                  stripe_rgb: tuple[int, int, int] | None = None, shield: ShieldSpec | None = None,
                  jacket: JacketSpec | None = None) -> "CableSpec":
        """
        Build a cable of identical conductors with a given overall diameter.

        The conductors are sized to fill what is left inside the shield and jacket.
        With one conductor and neither, that conductor simply IS ``od_mm`` across (the
        single-wire rule).

        :param key: The wire's key.
        :type key: str or bytes

        :param count: Number of conductors.
        :type count: int

        :param od_mm: The cable's overall outside diameter.
        :type od_mm: float

        :param conductor_dia_mm: Each metal conductor's diameter.
        :type conductor_dia_mm: float

        :param conductor_rgb: The metal's colour.
        :type conductor_rgb: tuple[int, int, int]

        :param insulation_rgb: The insulation's (primary) colour.
        :type insulation_rgb: tuple[int, int, int]

        :param stripe_rgb: The stripe colour, or ``None``.
        :type stripe_rgb: tuple[int, int, int] or None

        :param shield: The shield, or ``None``.
        :type shield: :class:`ShieldSpec` or None

        :param jacket: The jacket, or ``None``.
        :type jacket: :class:`JacketSpec` or None

        :returns: The cable.
        :rtype: :class:`CableSpec`
        """

        inside = od_mm / 2.0
        if shield is not None:
            inside -= shield.thickness_mm

        if jacket is not None:
            inside -= jacket.thickness_mm

        factor = _packing.pack_circles(tuple([1.0] * count))[1]
        conductor_od = 2.0 * inside / factor

        conductors = []
        for index in range(count):
            angle = 0.0
            if stripe_rgb is not None:
                angle = stripe_angle_for(key, index)

            conductors.append(ConductorSpec(
                conductor_dia_mm, conductor_od, conductor_rgb, insulation_rgb, stripe_rgb, angle))

        return cls(key, conductors, shield, jacket)

    @property
    @_check_types.do
    def conductor_centers_mm(self) -> tuple[tuple[float, float], ...]:
        """
        Each conductor's centre, relative to the cable's centre.

        :returns: One ``(x, y)`` per conductor, in mm.
        :rtype: tuple[tuple[float, float], ...]
        """

        return self._centers

    @property
    @_check_types.do
    def core_radius_mm(self) -> float:
        """
        The radius of the circle that holds every conductor.

        :returns: Radius in mm.
        :rtype: float
        """

        return self._core_radius_mm

    @property
    @_check_types.do
    def radius_mm(self) -> float:
        """
        The cable's overall outside radius (jacket included).

        :returns: Radius in mm.
        :rtype: float
        """

        return self._radius_mm

    @property
    @_check_types.do
    def od_mm(self) -> float:
        """
        The cable's overall outside diameter.

        :returns: Diameter in mm.
        :rtype: float
        """

        return self._radius_mm * 2.0


class PlacedCable:
    """
    A cable at a place in the cross-section.

    Public attributes:

    * cable: The :class:`CableSpec`.
    * x_mm: X of the cable's centre.
    * y_mm: Y of the cable's centre (+y is down).
    * angle_deg: Rotation the cable is drawn with.
    * lay_length_mm: Lay length of the layer it sits in (0.0 for an untwisted core
                     wire).
    """

    @_check_types.do
    def __init__(self, cable: CableSpec, x_mm: float, y_mm: float, angle_deg: float = 0.0,
                 lay_length_mm: float = 0.0):
        """
        Place a cable in the section.

        :param cable: The cable.
        :type cable: :class:`CableSpec`

        :param x_mm: X of the cable's centre.
        :type x_mm: float

        :param y_mm: Y of the cable's centre.
        :type y_mm: float

        :param angle_deg: Rotation the cable is drawn with.
        :type angle_deg: float

        :param lay_length_mm: Lay length of its layer, 0.0 for an untwisted core wire.
        :type lay_length_mm: float
        """

        self.cable = cable
        self.x_mm = x_mm
        self.y_mm = y_mm
        self.angle_deg = angle_deg
        self.lay_length_mm = lay_length_mm

    @property
    @_check_types.do
    def axis_distance_mm(self) -> float:
        """
        The cable centre's distance from the bundle axis (the wire's helix radius).

        :returns: Distance in mm.
        :rtype: float
        """

        return math.hypot(self.x_mm, self.y_mm)

    @_check_types.do
    def contains(self, x_mm: float, y_mm: float) -> bool:
        """
        Whether a point is inside the cable's overall outline.

        :param x_mm: X of the point.
        :type x_mm: float

        :param y_mm: Y of the point.
        :type y_mm: float

        :returns: ``True`` when the point is inside.
        :rtype: bool
        """

        return math.hypot(x_mm - self.x_mm, y_mm - self.y_mm) <= self.cable.radius_mm


class SectionSpec:
    """
    Everything the cross-section view draws.

    Public attributes:

    * cables: The placed cables, in drawing order.
    * envelope_dia_mm: Diameter of the bundle outline, 0.0 for none.
    * layer_dia_mm: Diameters of the layer guide rings.
    * run_length_mm: Length of bundle the section stands for (what the helix length
                     of a wire is worked from).
    """

    @_check_types.do
    def __init__(self, cables: list[PlacedCable] | None = None, envelope_dia_mm: float = 0.0,
                 layer_dia_mm: list[float] | None = None, run_length_mm: float = 0.0):
        """
        Store the contents of a cross-section.

        :param cables: The placed cables; the list is kept, not copied.
        :type cables: list[:class:`PlacedCable`] or None

        :param envelope_dia_mm: Diameter of the bundle outline.
        :type envelope_dia_mm: float

        :param layer_dia_mm: Diameters of the layer guide rings.
        :type layer_dia_mm: list[float] or None

        :param run_length_mm: Length of bundle the section stands for.
        :type run_length_mm: float
        """

        self.cables: list[PlacedCable] = []
        if cables is not None:
            self.cables = cables

        self.envelope_dia_mm = envelope_dia_mm

        self.layer_dia_mm: list[float] = []
        if layer_dia_mm is not None:
            self.layer_dia_mm = layer_dia_mm

        self.run_length_mm = run_length_mm

    @_check_types.do
    def content_radius_mm(self) -> float:
        """
        The radius, about the bundle axis, that holds everything drawn.

        :returns: Radius in mm.
        :rtype: float
        """

        radius = self.envelope_dia_mm / 2.0
        for placed in self.cables:
            radius = max(radius, placed.axis_distance_mm + placed.cable.radius_mm)

        return radius

    @_check_types.do
    def find(self, key: str | bytes) -> PlacedCable:
        """
        The placed cable with a key.

        :param key: The wire's key.
        :type key: str or bytes

        :returns: The placed cable.
        :rtype: :class:`PlacedCable`

        :raises KeyError: When there is none.
        """

        for placed in self.cables:
            if placed.cable.key == key:
                return placed

        raise KeyError(key)

    @_check_types.do
    def hit_test(self, x_mm: float, y_mm: float) -> PlacedCable | None:
        """
        The topmost cable under a point (the last one drawn).

        :param x_mm: X of the point.
        :type x_mm: float

        :param y_mm: Y of the point.
        :type y_mm: float

        :returns: The placed cable, or ``None`` over empty space.
        :rtype: :class:`PlacedCable` or None
        """

        for placed in reversed(self.cables):
            if placed.contains(x_mm, y_mm):
                return placed

        return None


class WireDetail:
    """
    What the information panel shows about one wire.

    Everything is already a display value; the current and the temperature are what
    the circuit solver found (``None`` when the wire is in no solved circuit).

    Public attributes:

    * name: Title of the wire.
    * part_number: Part number.
    * color: Primary colour name.
    * stripe_color: Stripe colour name, empty for none.
    * size: Wire size.
    * conductor_material: Conductor material.
    * insulation: Insulation type.
    * conductors: Number of conductors.
    * shielded: Whether it is shielded.
    * layer: Layer of the bundle it sits in.
    * lay_direction: Direction of the lay.
    * current_a: Current in amps, or ``None``.
    * max_temp_c: Approximate maximum temperature, or ``None``.
    * over_temp: Whether the temperature is over the rating.
    * runaway: Whether it is in thermal runaway.
    """

    @_check_types.do
    def __init__(self, name: str = '', part_number: str = '', color: str = '', stripe_color: str = '',
                 size: str = '', conductor_material: str = '', insulation: str = '', conductors: int = 1,
                 shielded: bool = False, layer: str = '', lay_direction: str = '',
                 current_a: float | None = None, max_temp_c: float | None = None,
                 over_temp: bool = False, runaway: bool = False):
        """
        Store the values shown for one wire.

        :param name: Title of the wire.
        :type name: str

        :param part_number: Part number.
        :type part_number: str

        :param color: Primary colour name.
        :type color: str

        :param stripe_color: Stripe colour name, empty for none.
        :type stripe_color: str

        :param size: Wire size.
        :type size: str

        :param conductor_material: Conductor material.
        :type conductor_material: str

        :param insulation: Insulation type.
        :type insulation: str

        :param conductors: Number of conductors.
        :type conductors: int

        :param shielded: Whether it is shielded.
        :type shielded: bool

        :param layer: Layer of the bundle it sits in.
        :type layer: str

        :param lay_direction: Direction of the lay.
        :type lay_direction: str

        :param current_a: Current in amps, or ``None``.
        :type current_a: float or None

        :param max_temp_c: Approximate maximum temperature, or ``None``.
        :type max_temp_c: float or None

        :param over_temp: Whether the temperature is over the rating.
        :type over_temp: bool

        :param runaway: Whether it is in thermal runaway.
        :type runaway: bool
        """

        self.name = name
        self.part_number = part_number
        self.color = color
        self.stripe_color = stripe_color
        self.size = size
        self.conductor_material = conductor_material
        self.insulation = insulation
        self.conductors = conductors
        self.shielded = shielded
        self.layer = layer
        self.lay_direction = lay_direction
        self.current_a = current_a
        self.max_temp_c = max_temp_c
        self.over_temp = over_temp
        self.runaway = runaway
