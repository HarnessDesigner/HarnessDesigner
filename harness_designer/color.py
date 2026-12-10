# © 2025-2026 Kevin G. Schlosser

"""
Colour helpers shared by the :mod:`harness_designer` UI and data model.
"""

import threading
import weakref
import colorsys
from PySide6 import QtGui

from . import app_mixins as _app_mixins
from . import check_types as _check_types


class ColorMeta(type):
    """
    Metaclass that caches :class:`Color` instances by database identifier.

    Constructing a :class:`Color` with a ``db_id`` returns the instance already
    alive for that id, so everything that uses one database colour shares one
    object and one set of change callbacks. The cache holds only weak references.
    Colours built without a ``db_id`` are never cached.
    """

    _instances: dict[bytes | int, weakref.ReferenceType] = {}

    # Guards `_instances` against concurrent mutation from multiple threads
    # and from weakref callbacks that CPython can fire on an arbitrary
    # thread. See the same fix in geometry/point.py, geometry/angle/angle.py
    # and database/global_db/bases.py.
    _instances_lock = threading.RLock()

    @classmethod
    @_check_types.do
    def _remove_ref(cls, ref: weakref.ReferenceType) -> None:
        """
        Remove a dead weak reference from the instance cache.

        Used as the callback of every :class:`weakref.ref`
        stored in ``_instances``.

        :param ref: Weak reference previously stored in ``_instances``.
        :type ref: weakref.ReferenceType
        """

        with cls._instances_lock:
            for key, value in list(cls._instances.items()):
                if value == ref:
                    del cls._instances[key]
                    return

    @_check_types.do
    def __call__(cls, r: float | int, g: float | int,
                 b: float | int, a: float | int = 255,
                 db_id: bytes | int | None = None) -> "Color":

        """
        Create or reuse a :class:`Color` for the supplied RGBA values.

        When ``db_id`` is given and a colour for it is still alive,
        that instance is returned unchanged and the supplied channel values
        are ignored.

        :param r: Red component.
        :type r: float | int

        :param g: Green component.
        :type g: float | int

        :param b: Blue component.
        :type b: float | int

        :param a: Alpha component.
        :type a: float | int

        :param db_id: Cache key tied to database-backed colours. ``None``
                      creates an uncached instance.
        :type db_id: bytes | int | None

        :returns: A colour instance, potentially reused from the cache.
        :rtype: :class:`Color`
        """

        if db_id is not None:
            with cls._instances_lock:
                if db_id not in cls._instances:
                    instance = type.__call__(cls, r, g, b, a, db_id)

                    cls._instances[db_id] = weakref.ref(
                        instance, cls._remove_ref)

                elif cls._instances[db_id]() is None:
                    # Handle edge case where a reference has been removed
                    # but the reference object has not yet been removed from
                    # the dict. We have to make sure that we delete the key
                    # before adding the object again because of the internal
                    # mechanics in weakref and not wanting it to remove
                    # the newly added reference
                    del cls._instances[db_id]
                    instance = type.__call__(cls, r, g, b, a, db_id)
                    cls._instances[db_id] = weakref.ref(
                        instance, cls._remove_ref)

                else:
                    instance = cls._instances[db_id]()
        else:
            instance = type.__call__(cls, r, g, b, a, db_id)

        return instance


class Color(_app_mixins.CallbackMixin, metaclass=ColorMeta):
    """
    A framework-agnostic RGBA colour with change notification.

    The class replaces a previous ``wx.Colour`` subclass and keeps the same
    public API so that the rest of the code base needed no changes. Channels
    are stored internally as plain Python ints (0-255). Instances built with
    a ``db_id`` are weak-reference singletons (see :class:`ColorMeta`), and
    bound callbacks are told about every channel change
    (see :class:`~harness_designer.app_mixins.CallbackMixin`).

    Public members:

    * ``GetRed`` / ``GetGreen`` / ``GetBlue`` / ``GetAlpha``: Single channels.
    * ``GetRGBA``: Packed 32-bit integer.
    * ``Set`` / ``SetRGB`` / ``SetRGBA``: Change the channels.
    * ``rgb`` / ``rgba``: Int tuple properties.
    * ``rgb_scalar`` / ``rgba_scalar``: Float tuple properties.
    * ``GetLighterColor`` / ``GetDarkerColor``: Adjusted copies.
    * ``to_qcolor``: A :class:`~PySide6.QtGui.QColor` for Qt widgets.
    * ``db_id``: The database identifier, or ``None``.
    """

    @_check_types.do
    def __init__(self, r: int | float, g: int | float,
                 b: int | float, a: int | float = 255,
                 db_id: bytes | int | None = None):
        """
        Initialise a colour from integer or scalar channel values.

        Float channels are read as scalars (0.0-1.0) and scaled by 255
        with rounding; int channels are taken as they are.

        :param r: Red channel.
        :type r: int | float

        :param g: Green channel.
        :type g: int | float

        :param b: Blue channel.
        :type b: int | float

        :param a: Alpha channel.
        :type a: int | float

        :param db_id: Database identifier used for caching.
        :type db_id: bytes | int | None
        """

        self.db_id = db_id

        self._r, self._g, self._b, self._a = [int(round(item * 255.0))
                                              if isinstance(item, float)
                                              else int(item)
                                              for item in (r, g, b, a)]

        self.__callbacks__ = []
        self.__unbound_callbacks__ = []
        self.__ref_count__ = 0

    @_check_types.do
    def GetRed(self) -> int:
        """
        Return the red channel.

        :returns: Red value in the range 0-255.
        :rtype: int
        """

        return self._r

    @_check_types.do
    def GetGreen(self) -> int:
        """
        Return the green channel.

        :returns: Green value in the range 0-255.
        :rtype: int
        """

        return self._g

    @_check_types.do
    def GetBlue(self) -> int:
        """
        Return the blue channel.

        :returns: Blue value in the range 0-255.
        :rtype: int
        """

        return self._b

    @_check_types.do
    def GetAlpha(self) -> int:
        """
        Return the alpha channel.

        :returns: Alpha value in the range 0-255.
        :rtype: int
        """

        return self._a

    @_check_types.do
    def GetRGBA(self) -> int:
        """
        Return the colour packed into one 32-bit RGBA integer.

        :returns: ``r << 24 | g << 16 | b << 8 | a``.
        :rtype: int
        """

        return (self._r << 24) | (self._g << 16) | (self._b << 8) | self._a

    @_check_types.do
    def IsOk(self) -> bool:  # NOQA
        """
        Report whether this colour instance is valid.

        :returns: Always ``True`` for this implementation.
        :rtype: bool
        """

        return True

    # ------------------------------------------------------------------
    # wx.Colour-compatible setters
    # ------------------------------------------------------------------

    @_check_types.do
    def Set(self, *RGBA: int | float) -> None:
        """
        Set channel values and notify the bound callbacks.

        Float values are read as scalars and multiplied by 255; int values
        are taken as they are.

        :param RGBA: One of:

                     * one value: A packed ``0xRRGGBBAA`` integer.
                     * three values: Red, green and blue; alpha is kept.
                     * four values: Red, green, blue and alpha.

        :type RGBA: int | float

        :raises ValueError: If any other number of arguments is supplied.
        """

        if len(RGBA) == 1:
            val = RGBA[0]
            self._r = (val >> 24) & 0xFF
            self._g = (val >> 16) & 0xFF
            self._b = (val >> 8) & 0xFF
            self._a = val & 0xFF
            self._process_callbacks()

        elif len(RGBA) == 3:
            self._r, self._g, self._b = [int(item * 255)
                                         if isinstance(item, float)
                                         else int(item)
                                         for item in RGBA]

            self._process_callbacks()

        elif len(RGBA) == 4:
            self._r, self._g, self._b, self._a = [int(item * 255)
                                                  if isinstance(item, float)
                                                  else int(item)
                                                  for item in RGBA]

            self._process_callbacks()

        else:
            raise ValueError(
                f'Set() expects 1, 3 or 4 arguments, got {len(RGBA)}')

    @_check_types.do
    def SetRGBA(self, *RGBA: int | float) -> None:
        """
        Set all four channels and notify the bound callbacks.

        :param RGBA: One of:

                     * one value: A packed ``0xRRGGBBAA`` integer.
                     * four values: Red, green, blue and alpha. Floats are
                                    read as scalars and multiplied by 255.
        :type RGBA: int | float

        :raises ValueError: If any other number of arguments is supplied.
        """

        if len(RGBA) == 1:
            val = RGBA[0]
            self._r = (val >> 24) & 0xFF
            self._g = (val >> 16) & 0xFF
            self._b = (val >> 8) & 0xFF
            self._a = val & 0xFF
            self._process_callbacks()

        elif len(RGBA) == 4:
            self._r, self._g, self._b, self._a = [int(item * 255)
                                                  if isinstance(item, float)
                                                  else int(item)
                                                  for item in RGBA]

            self._process_callbacks()

        else:
            raise ValueError(
                f'SetRGBA() expects 1 or 4 arguments, got {len(RGBA)}')

    @_check_types.do
    def SetRGB(self, *RGB: int | float) -> None:
        """
        Set the colour channels, keeping alpha, and notify the bound callbacks.

        :param RGB: One of:

                    * one value: A packed ``0xRRGGBB`` integer.
                    * three values: Red, green and blue. Floats are read
                                    as scalars and multiplied by 255.
        :type RGB: int | float

        :raises ValueError: If any other number of arguments is supplied.
        """

        if len(RGB) == 1:
            val = RGB[0]
            self._r = (val >> 16) & 0xFF
            self._g = (val >> 8) & 0xFF
            self._b = val & 0xFF
            self._process_callbacks()

        elif len(RGB) == 3:
            self._r, self._g, self._b = [int(item * 255)
                                         if isinstance(item, float)
                                         else int(item)
                                         for item in RGB]

            self._process_callbacks()

        else:
            raise ValueError(
                f'SetRGB() expects 1 or 3 arguments, got {len(RGB)}')

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    @_check_types.do
    def rgb_scalar(self) -> tuple[float, float, float]:
        """
        Return the RGB channels normalised to the range 0.0-1.0.

        :returns: Scalar RGB tuple.
        :rtype: tuple[float, float, float]
        """

        return self._r / 255.0, self._g / 255.0, self._b / 255.0

    @property
    @_check_types.do
    def rgba_scalar(self) -> tuple[float, float, float, float]:
        """
        Return the RGBA channels normalised to the range 0.0-1.0.

        :returns: Scalar RGBA tuple.
        :rtype: tuple[float, float, float, float]
        """

        return (self._r / 255.0, self._g / 255.0,
                self._b / 255.0, self._a / 255.0)

    @property
    @_check_types.do
    def rgba(self) -> tuple[int, int, int, int]:
        """
        Return the integer RGBA channels.

        :returns: RGBA tuple with values in the range 0-255.
        :rtype: tuple[int, int, int, int]
        """

        return self._r, self._g, self._b, self._a

    @rgba.setter
    @_check_types.do
    def rgba(self, value: tuple[int, int, int, int]):
        """
        Set the four channels and notify the bound callbacks.

        :param value: New ``(r, g, b, a)`` tuple.
        :type value: tuple[int, int, int, int]
        """

        r, g, b, a = value
        self.SetRGBA(r, g, b, a)

    @property
    @_check_types.do
    def rgb(self) -> tuple[int, int, int]:
        """
        Return the integer RGB channels.

        :returns: RGB tuple with values in the range 0-255.
        :rtype: tuple[int, int, int]
        """

        return self._r, self._g, self._b

    @rgb.setter
    @_check_types.do
    def rgb(self, value: tuple[int, int, int]):
        """
        Set the RGB channels while preserving alpha.

        :param value: New ``(r, g, b)`` tuple.
        :type value: tuple[int, int, int]
        """

        r, g, b = value
        self.rgba = (r, g, b, self._a)

    # ------------------------------------------------------------------
    # Dunder helpers
    # ------------------------------------------------------------------

    @_check_types.do
    def __int__(self) -> int:
        """
        Pack this colour into an integer.

        :returns: Packed RGBA value, as :meth:`GetRGBA`.
        :rtype: int
        """

        return self.GetRGBA()

    @_check_types.do
    def __repr__(self) -> str:
        """
        Return a developer-friendly representation.

        :returns: The channel values, plus ``db_id`` when it is set.
        :rtype: str
        """

        return (f'Color(r={self._r}, g={self._g}, b={self._b}, a={self._a}'
                + (f', db_id={self.db_id!r}' if self.db_id else '') + ')')

    @_check_types.do
    def __eq__(self, other: object) -> bool:
        """
        Compare colours by channel values.

        :param other: Object to compare against.
        :type other: object

        :returns: ``True`` when the RGBA channels match, ``NotImplemented`` when
                  ``other`` is not a :class:`Color`.
        :rtype: bool
        """

        if isinstance(other, Color):
            return ((self._r, self._g, self._b, self._a) ==
                    (other._r, other._g, other._b, other._a))

        return NotImplemented

    @_check_types.do
    def __hash__(self) -> int:
        """
        Return a hash based on the RGBA channel values.

        :returns: Hash of the colour.
        :rtype: int
        """

        return hash((self._r, self._g, self._b, self._a))

    # ------------------------------------------------------------------
    # Static / class helpers
    # ------------------------------------------------------------------

    @staticmethod
    @_check_types.do
    def from_int(rgba: int) -> "Color":
        """
        Construct a colour from a packed RGBA integer.

        :param rgba: Packed ``0xRRGGBBAA`` value.
        :type rgba: int

        :returns: New, uncached colour instance.
        :rtype: :class:`Color`
        """

        r = (rgba >> 24) & 0xFF
        g = (rgba >> 16) & 0xFF
        b = (rgba >> 8) & 0xFF
        a = rgba & 0xFF

        return Color(r, g, b, a)

    # ------------------------------------------------------------------
    # Colour manipulation
    # ------------------------------------------------------------------

    @_check_types.do
    def GetLighterColor(self, percentage: int | float = 25) -> "Color":
        """
        Return a lighter copy of this colour.

        The HSV value is raised by ``percentage`` of itself and the resulting
        channels are capped at 255. Alpha is unchanged.

        :param percentage: Percentage increase applied to the HSV value.
        :type percentage: int | float

        :returns: Lightened colour.
        :rtype: :class:`Color`
        """

        a = self._a
        h, s, v = colorsys.rgb_to_hsv(*self.rgb_scalar)
        v += v * (percentage / 100.0)
        r, g, b = colorsys.hsv_to_rgb(h, s, v)

        return Color(min(255, int(round(r * 255))),
                     min(255, int(round(g * 255))),
                     min(255, int(round(b * 255))),
                     a)

    @_check_types.do
    def GetDarkerColor(self, percentage: int | float = 25) -> "Color":
        """
        Return a darker copy of this colour.

        The HSV value is lowered by ``percentage`` of itself.
        Alpha is unchanged.

        :param percentage: Percentage decrease applied to the HSV value.
        :type percentage: int | float

        :returns: Darkened colour.
        :rtype: :class:`Color`
        """

        a = self._a
        h, s, v = colorsys.rgb_to_hsv(*self.rgb_scalar)
        v -= v * (percentage / 100.0)
        r, g, b = colorsys.hsv_to_rgb(h, s, v)

        return Color(min(255, int(round(r * 255))),
                     min(255, int(round(g * 255))),
                     min(255, int(round(b * 255))),
                     a)

    # ------------------------------------------------------------------
    # Qt interop helper
    # ------------------------------------------------------------------

    @_check_types.do
    def to_qcolor(self) -> QtGui.QColor:
        """
        Return a Qt colour with the same channels.

        :returns: New Qt colour.
        :rtype: :class:`~PySide6.QtGui.QColor`
        """

        return QtGui.QColor(self._r, self._g, self._b, self._a)

    @staticmethod
    @_check_types.do
    def from_qcolor(qc: QtGui.QColor, db_id: bytes | None = None) -> "Color":
        """
        Construct a :class:`Color` from a Qt colour.

        :param qc: Qt colour to copy the channels from.
        :type qc: :class:`~PySide6.QtGui.QColor`

        :param db_id: Database identifier used for caching. When a colour
                      with this id is already alive it is returned and ``qc``
                      is ignored.
        :type db_id: bytes | None

        :returns: The colour for ``qc``.
        :rtype: :class:`Color`
        """

        return Color(qc.red(), qc.green(), qc.blue(), qc.alpha(), db_id)
