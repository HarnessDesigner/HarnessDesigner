# © 2025-2026 Kevin G. Schlosser

"""
Layered preview images of wires and cables.

One :class:`~harness_designer.image.Image` subclass per kind of picture, each of
which knows how to assemble its own from the PNG layers in ``image/images``:

* :class:`TwistedWireImage`: a twisted pair or triple, bare or in a jacket
                             and/or braid shield;
* :class:`CableImage`: one to three straight conductors in a jacket and/or braid
                       shield;
* :class:`CoaxImage`: a stripped coax end (jacket, braid, dielectric, center
                      conductor);
* :class:`WireImage`: a single conductor (insulation, stripe, bare core);
* :class:`WireLoopImage`: the ring of a wire service loop.

:func:`build_image` is the one entry point: it takes a database row (or a
:class:`WireImageRow`), decides which class draws it and returns the image
(``images.build_wire(row)`` calls it). Everything else in this module is
private.

The layer files are made by ``diagnostics/make_wire_layers.py`` and the layout
numbers below must stay in step with it. Every color layer is a white mask that
is recolored here and every shadow layer is black with alpha only. They are
400 x 100 (the service loop's are 200 x 200), with the left edge a flat cut and
the insulation ending at x = 300, like ``wire_base``, ``wire_stripe``,
``wire_conductor`` and ``wire_shadow``.

Layers are combined with true alpha compositing
(:func:`~PIL.Image.alpha_composite`), not ``Image.__add__`` (a masked paste), so
the soft edges where two twisted wires cross do not pick up the color of the
layer underneath.

The layers are read straight from the ``images`` folder next to this file (and
kept), not through the lazy image loader. The classes cache themselves: the
same colors give the same image (:class:`_CableImageMeta`, the metaclass
pattern of ``ColorMeta``), and the cache keeps its images, so scrolling a list
of wires never draws one twice; callers just create one.

This module is imported on demand (``from ...image import wire_images``), not by
``image/__init__.py``: the classes subclass ``Image``, which only exists once
``__init__`` has run.
"""

from typing import TYPE_CHECKING, Any, NamedTuple, Union as _Union

import functools
import os
import threading
import numpy as np
from PIL import Image as _PilImage

from . import Image
from . import utils
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..database.global_db import color as _color
    from ..database.global_db import wire as _wire
    from ..database.global_db import wire_conductor as _wire_conductor
    from ..database.project_db import pjt_wire as _pjt_wire
    from ..database.project_db import pjt_wire_service_loop as _pjt_wire_service_loop


_Rgb = tuple[int, int, int]

_IMAGES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'images')

_WIDTH = 400
_HEIGHT = 100

# x of the end of the insulation in every layer image
_INSULATION_END = 300

# Layout of a jacketed cable (straight conductors, or a twisted group): jacket 0..170, exposed braid 155..235, the
# conductors come out of the braid and end at x = 350 / 360 with their bare ends running to the edge.
_TWISTED_GROUP_SCALE = 0.84  # a twisted pair / triple image is 100 px across, scaled down to the braid's 84 px
_TWISTED_GROUP_END = 350
_STRAIGHT_GROUP_END = 360
# a straight conductor is stretched to the left, under the jacket, from here
_STRAIGHT_GROUP_START = 140

# Coax: jacket 0..140, braid 125..215, dielectric and the centre conductor are the plain wire image scaled down
_COAX_INNER_SCALE = 0.52
_COAX_INNER_END = 335

# (scale, vertical offsets from the centre) of 1, 2 and 3 straight conductors inside a jacket. Three: two behind and
# one in front, drawn last.
_STRAIGHT_LAYOUT = {
    1: (0.5, (0.0,)),
    2: (0.42, (-21.0, 21.0)),
    3: (0.39, (-19.5, 19.5, 0.0)),
}

# at most this many conductors are drawn
_MAX_CONDUCTORS = 3


class _Look(NamedTuple):
    """
    The colors of one conductor.

    Public attributes:

    * base: Insulation color.
    * stripe: Stripe color, or ``None`` for no stripe.
    * core: Color of the bare conductor.
    """

    base: _Rgb
    stripe: _Rgb | None
    core: _Rgb


@functools.lru_cache(maxsize=None)
@_check_types.do
def _layer(name: str) -> _PilImage.Image:
    """
    Read a layer image from the ``images`` folder, once, and keep it.

    The returned image is shared: never draw on it.

    :param name: File name without the ``.png`` extension.
    :type name: str

    :returns: The ``RGBA`` layer.
    :rtype: :class:`~PIL.Image.Image`
    """

    with _PilImage.open(os.path.join(_IMAGES_DIR, name + '.png')) as f:
        return f.convert('RGBA')


@_check_types.do
def _rgb(color: "_color.Color") -> _Rgb:
    """
    Get a color as a plain ``(r, g, b)`` tuple.

    :param color: Color to convert.
    :type color: :class:`~harness_designer.database.global_db.color.Color`

    :returns: Red, green and blue, 0 to 255 each.
    :rtype: tuple[int, int, int]
    """

    ui = color.ui

    return ui.GetRed(), ui.GetGreen(), ui.GetBlue()


@_check_types.do
def _rgb_or_none(color: _Union["_color.Color", None]) -> _Rgb | None:
    """
    Get :func:`_rgb` of a color, passing ``None`` through.

    :param color: Color to convert.
    :type color: :class:`~harness_designer.database.global_db.color.Color` | None

    :returns: ``(r, g, b)``, or ``None``.
    :rtype: tuple[int, int, int] | None
    """

    return None if color is None else _rgb(color)


@_check_types.do
def _looks(conductors: list[tuple]) -> list[_Look]:
    """
    Turn conductor color tuples into :class:`_Look` values.

    Only the first three conductors are kept.

    :param conductors: One ``(insulation, stripe or None, bare core)`` tuple of
                       colors per conductor.
    :type conductors: list[tuple]

    :returns: The same colors as RGB tuples.
    :rtype: list[_Look]
    """

    return [_Look(_rgb(base), _rgb_or_none(stripe), _rgb(core))
            for base, stripe, core in conductors[:_MAX_CONDUCTORS]]


@_check_types.do
def _recolor(layer: _PilImage.Image, rgb: _Rgb) -> _PilImage.Image:
    """
    Replace a mask layer's color while keeping its alpha.

    :param layer: ``RGBA`` mask.
    :type layer: :class:`~PIL.Image.Image`

    :param rgb: Color to paint the mask.
    :type rgb: tuple[int, int, int]

    :returns: A recolored copy.
    :rtype: :class:`~PIL.Image.Image`
    """

    arr = np.array(layer)
    arr[..., 0] = rgb[0]
    arr[..., 1] = rgb[1]
    arr[..., 2] = rgb[2]

    return _PilImage.fromarray(arr, 'RGBA')


@_check_types.do
def _over(*layers: _PilImage.Image) -> _PilImage.Image:
    """
    Alpha composite layers, the first one at the bottom.

    :param layers: ``RGBA`` images of the same size.
    :type layers: :class:`~PIL.Image.Image`

    :returns: The composite, a new image.
    :rtype: :class:`~PIL.Image.Image`
    """

    result = layers[0].copy()
    for layer in layers[1:]:
        result = _PilImage.alpha_composite(result, layer)

    return result


@_check_types.do
def _single_wire(look: _Look) -> _PilImage.Image:
    """
    Draw the plain single wire picture of one conductor.

    The layers are the insulation, the stripe if there is one, the bare core and
    the shadow.

    :param look: Colors of the conductor.
    :type look: _Look

    :returns: A 400 x 100 image.
    :rtype: :class:`~PIL.Image.Image`
    """

    layers = [_recolor(_layer('wire_base'), look.base)]

    if look.stripe is not None:
        layers.append(_recolor(_layer('wire_stripe'), look.stripe))

    layers.append(_recolor(_layer('wire_conductor'), look.core))
    layers.append(_layer('wire_shadow'))

    return _over(*layers)


@_check_types.do
def _twisted_wires(looks: list[_Look]) -> _PilImage.Image:
    """
    Draw a twisted pair (2 conductors) or triple (3 conductors).

    Each conductor has its own base, stripe and bare core layer, so any of them
    can be striped or not, in any color. The layers are already cut where the
    wires cross, so their order does not matter.

    :param looks: Colors of the conductors, in order.
    :type looks: list[_Look]

    :returns: A 400 x 100 image.
    :rtype: :class:`~PIL.Image.Image`

    :raises ValueError: If there are fewer than two conductors.
    """

    if len(looks) < 2:
        raise ValueError('a twisted cable needs at least two conductors')

    prefix = f'twisted{len(looks)}'

    layers = [_recolor(_layer(f'{prefix}_base_{i + 1}'), look.base)
              for i, look in enumerate(looks)]

    layers += [_recolor(_layer(f'{prefix}_stripe_{i + 1}'), look.stripe)
               for i, look in enumerate(looks)
               if look.stripe is not None]

    layers += [_recolor(_layer(f'{prefix}_conductor_{i + 1}'), look.core)
               for i, look in enumerate(looks)]

    layers.append(_layer(f'{prefix}_shadow'))

    return _over(*layers)


@_check_types.do
def _place(image: _PilImage.Image, scale: float, insulation_end: float,
           y_center: float = 50.0) -> _PilImage.Image:

    """
    Scale a wire picture and position the end of its insulation.

    The result is a transparent 400 x 100 canvas; whatever falls outside it is
    cropped.

    :param image: A 400 x 100 wire picture.
    :type image: :class:`~PIL.Image.Image`

    :param scale: Uniform scale factor.
    :type scale: float

    :param insulation_end: X on the canvas where the insulation (at x = 300 in
                           *image*) should end.
    :type insulation_end: float

    :param y_center: Y on the canvas for the wire's center line.
    :type y_center: float

    :returns: A 400 x 100 image.
    :rtype: :class:`~PIL.Image.Image`
    """

    w = max(1, round(_WIDTH * scale))
    h = max(1, round(_HEIGHT * scale))
    small = image.resize((w, h), _PilImage.Resampling.LANCZOS)

    left = round(insulation_end - _INSULATION_END * scale)
    top = round(y_center - h / 2)

    if left < 0:
        small = small.crop((-left, 0, w, h))
        left = 0

    canvas = _PilImage.new(
        'RGBA', (_WIDTH, _HEIGHT), (0, 0, 0, 0))

    canvas.alpha_composite(
        small, (left, max(top, 0)), (0, max(-top, 0)))

    return canvas


@_check_types.do
def _straight_group(looks: list[_Look]) -> _PilImage.Image:
    """
    Draw one to three straight conductors side by side for a jacket.

    Each conductor is the ordinary single wire picture scaled down. Its
    insulation is lengthened to the left, to run in under the jacket, by repeating
    its first column (taken from a copy without the stripe, so the stripe is not
    smeared).

    :param looks: Colors of the conductors.
    :type looks: list[_Look]

    :returns: A 400 x 100 image.
    :rtype: :class:`~PIL.Image.Image`
    """

    scale, offsets = _STRAIGHT_LAYOUT[len(looks)]
    end = _STRAIGHT_GROUP_END
    left = round(end - _INSULATION_END * scale)

    result = _PilImage.new(
        'RGBA', (_WIDTH, _HEIGHT), (0, 0, 0, 0))

    for look, offset in zip(looks, offsets):
        y = 50.0 + offset
        plain = _place(
            _single_wire(_Look(look.base, None, look.core)), scale, end, y)

        full = _place(_single_wire(look), scale, end, y)

        arr = np.array(plain)
        filler = np.zeros_like(arr)
        filler[:, _STRAIGHT_GROUP_START:left + 1, :] = arr[:, left + 1:left + 2, :]

        result = _over(result, _PilImage.fromarray(filler, 'RGBA'), full)

    return result


@_check_types.do
def _jacketed(group: _PilImage.Image, jacket: _Rgb | None,
              shield: _Rgb | None) -> _PilImage.Image:

    """
    Lay a braid shield and an outer jacket over a conductor group.

    A shield with no jacket is the braid alone, running to the left edge. A
    jacket with no shield stops at x = 170 and the conductors come straight out
    of it.

    :param group: The conductors, from :func:`_straight_group` or a scaled
                  :func:`_twisted_wires` picture.
    :type group: :class:`~PIL.Image.Image`

    :param jacket: Jacket color, or ``None`` for no jacket.
    :type jacket: tuple[int, int, int] | None

    :param shield: Braid color, or ``None`` for no shield.
    :type shield: tuple[int, int, int] | None

    :returns: A 400 x 100 image.
    :rtype: :class:`~PIL.Image.Image`
    """

    layers = [group]

    if shield is not None:
        name = 'cable_shield' if jacket is not None else 'cable_shield_bare'
        layers += [_recolor(_layer(name), shield), _layer(name + '_shadow')]

    if jacket is not None:
        layers += [_recolor(_layer('cable_jacket'), jacket),
                   _layer('cable_jacket_shadow')]

    return _over(*layers)


@_check_types.do
def _color_name(color: _Union["_color.Color", None]) -> str | None:
    """
    Get a color's name, the thing cache keys are made of.

    :param color: The color.
    :type color: :class:`~harness_designer.database.global_db.color.Color` | None

    :returns: The name, or ``None`` for ``None``.
    :rtype: str | None
    """

    return None if color is None else color.name


@_check_types.do
def _conductor_names(conductors: list[tuple]) -> tuple:
    """
    Turn conductor color tuples into name tuples for a cache key.

    Only the first three conductors count.

    :param conductors: One ``(insulation, stripe or None, core)`` tuple of colors
                       per conductor.
    :type conductors: list[tuple]

    :returns: The same tuples with every color replaced by its name.
    :rtype: tuple
    """

    return tuple(tuple(_color_name(color) for color in conductor)
                 for conductor in conductors[:_MAX_CONDUCTORS])


class _CableImageMeta(type):
    """
    Metaclass that shares one image per combination of colors.

    The same pattern as ``ColorMeta`` and ``_EntrySingleton``: asking for a cable
    image with the same colors as one already made returns that image instead of
    drawing it again.

    The cache holds the images themselves (strong references, not weak ones like
    ``ColorMeta``'s) and is never emptied: an image is a few KB of PNG data, and
    one freed while the user scrolls a list of wires would have to be drawn again
    as its row comes back into view. Each class has its own cache and lock, and
    says what makes two images the same by defining ``_cache_key`` with the
    signature of its ``__init__``.
    """

    @_check_types.do
    def __init__(cls, name: str, bases: tuple[type, ...], dct: dict[str, Any]):
        """
        Give a new image class its own empty cache and lock.

        :param name: Name of the class being created.
        :type name: str

        :param bases: Base classes of the class.
        :type bases: tuple[type, ...]

        :param dct: Namespace of the class body.
        :type dct: dict[str, ~typing.Any]
        """

        super().__init__(name, bases, dct)

        # the images are made from the GUI thread and from worker threads,
        # so a lock guards the dict
        cls._instances = {}
        cls._instances_lock = threading.RLock()

    @_check_types.do
    def __call__(cls, *args: Any, **kwargs: Any) -> "_CableImage":
        """
        Return the image made from these colors, making it on first use.

        :param args: Positional arguments of the class's ``__init__``.
        :type args: tuple

        :param kwargs: Keyword arguments of the class's ``__init__``.
        :type kwargs: dict

        :returns: A new or cached image.
        :rtype: :class:`_CableImage`
        """

        key = cls._cache_key(*args, **kwargs)  # NOQA

        with cls._instances_lock:
            instance = cls._instances.get(key)

            if instance is None:
                instance = type.__call__(cls, *args, **kwargs)
                cls._instances[key] = instance

        return instance


class _CableImage(Image, metaclass=_CableImageMeta):
    """
    Base of the cable pictures: an image made from a finished PIL image.

    A subclass defines ``_cache_key``, a classmethod taking the arguments of its
    ``__init__`` and returning a hashable key made from color NAMES, which
    :class:`_CableImageMeta` uses to share images.
    """

    @classmethod
    def _cache_key(cls, *args: Any, **kwargs: Any) -> tuple:
        """
        Build the key that identifies a picture; subclasses override this.

        :param args: Positional arguments of the class's ``__init__``.
        :type args: tuple

        :param kwargs: Keyword arguments of the class's ``__init__``.
        :type kwargs: dict

        :returns: The key.
        :rtype: tuple

        :raises NotImplementedError: Always, in this base class.
        """

        raise NotImplementedError

    @_check_types.do
    def __init__(self, name: str, pil: _PilImage.Image):
        """
        Store a finished picture as PNG data.

        :param name: Logical asset name.
        :type name: str

        :param pil: The finished picture. It is closed here.
        :type pil: :class:`~PIL.Image.Image`
        """

        super().__init__(name, png_data=utils.pil_image_2_png_bytes(pil))
        pil.close()


class TwistedWireImage(_CableImage):
    """
    A twisted pair or triple, bare or in a jacket and/or braid shield.

    Each conductor can be striped or not, in its own color. A wire with no jacket
    (the "no color" row) gets ``jacket_color=None``. More than three conductors
    draw only the first three. The same colors give the same image (see
    :class:`_CableImageMeta`).
    """

    @classmethod
    @_check_types.do
    def _cache_key(
        cls,
        conductors: list[tuple],
        jacket_color: _Union["_color.Color", None] = None,
        shield_color: _Union["_color.Color", None] = None
    ) -> tuple:
        """
        Build the cache key from the color names.

        :param conductors: One ``(insulation, stripe or None, core)`` tuple of colors
                           per conductor, in order.
        :type conductors: list[tuple]

        :param jacket_color: Jacket color, or ``None`` for no jacket.
        :type jacket_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :param shield_color: Braid color, or ``None`` for no shield.
        :type shield_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :returns: The conductor, jacket and shield color names.
        :rtype: tuple
        """

        return (_conductor_names(conductors),
                _color_name(jacket_color),
                _color_name(shield_color))

    @_check_types.do
    def __init__(
        self,
        conductors: list[tuple],
        jacket_color: _Union["_color.Color", None] = None,
        shield_color: _Union["_color.Color", None] = None
    ):
        """
        Draw the twisted conductors and any jacket and braid over them.

        :param conductors: One ``(insulation, stripe or None, core)`` tuple of colors
                           per conductor, in order, at least two.
        :type conductors: list[tuple]

        :param jacket_color: Jacket color, or ``None`` for no jacket.
        :type jacket_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :param shield_color: Braid color, or ``None`` for no shield.
        :type shield_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :raises ValueError: If there are fewer than two conductors.
        """

        jacket = _rgb_or_none(jacket_color)
        shield = _rgb_or_none(shield_color)

        twisted = _twisted_wires(_looks(conductors))

        if jacket is None and shield is None:
            pil = twisted
        else:
            pil = _jacketed(_place(
                twisted, _TWISTED_GROUP_SCALE, _TWISTED_GROUP_END), jacket, shield)  # NOQA

        super().__init__('twisted', pil)


class CableImage(_CableImage):
    """
    One to three straight conductors in a jacket and/or braid shield.

    More than three conductors draw only the first three. The same colors give the
    same image (see :class:`_CableImageMeta`).
    """

    @classmethod
    @_check_types.do
    def _cache_key(
        cls,
        conductors: list[tuple],
        jacket_color: _Union["_color.Color", None],
        shield_color: _Union["_color.Color", None] = None
    ) -> tuple:
        """
        Build the cache key from the color names.

        :param conductors: One ``(insulation, stripe or None, core)`` tuple of colors
                           per conductor, in order.
        :type conductors: list[tuple]

        :param jacket_color: Jacket color, or ``None`` for no jacket.
        :type jacket_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :param shield_color: Braid color, or ``None`` for no shield.
        :type shield_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :returns: The conductor, jacket and shield color names.
        :rtype: tuple
        """

        return (_conductor_names(conductors),
                _color_name(jacket_color),
                _color_name(shield_color))

    @_check_types.do
    def __init__(
        self,
        conductors: list[tuple],
        jacket_color: _Union["_color.Color", None],
        shield_color: _Union["_color.Color", None] = None
    ):
        """
        Draw the straight conductors and the jacket and braid over them.

        :param conductors: One ``(insulation, stripe or None, core)`` tuple of colors
                           per conductor, in order, at least one.
        :type conductors: list[tuple]

        :param jacket_color: Jacket color, or ``None`` for no jacket.
        :type jacket_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :param shield_color: Braid color, or ``None`` for no shield.
        :type shield_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :raises ValueError: If there are no conductors.
        """

        looks = _looks(conductors)

        if not looks:
            raise ValueError('a cable needs at least one conductor')

        jacket = _jacketed(_straight_group(looks),
                           _rgb_or_none(jacket_color),
                           _rgb_or_none(shield_color))

        super().__init__('cable', jacket)


class CoaxImage(_CableImage):
    """
    A stripped coax end.

    Shows the jacket, the exposed braid, the dielectric and the center conductor.
    The same colors give the same image (see :class:`_CableImageMeta`).
    """

    @classmethod
    @_check_types.do
    def _cache_key(
        cls,
        jacket_color: "_color.Color",
        shield_color: "_color.Color",
        dielectric_color: "_color.Color",
        core_color: "_color.Color"
    ) -> tuple:
        """
        Build the cache key from the color names.

        :param jacket_color: Jacket color.
        :type jacket_color: :class:`~harness_designer.database.global_db.color.Color`

        :param shield_color: Braid color.
        :type shield_color: :class:`~harness_designer.database.global_db.color.Color`

        :param dielectric_color: Color of the insulation around the center
                                 conductor.
        :type dielectric_color: :class:`~harness_designer.database.global_db.color.Color`

        :param core_color: Color of the center conductor.
        :type core_color: :class:`~harness_designer.database.global_db.color.Color`

        :returns: The four color names.
        :rtype: tuple
        """

        return (_color_name(jacket_color),
                _color_name(shield_color),
                _color_name(dielectric_color),
                _color_name(core_color))

    @_check_types.do
    def __init__(
        self,
        jacket_color: "_color.Color",
        shield_color: "_color.Color",
        dielectric_color: "_color.Color",
        core_color: "_color.Color"
    ):
        """
        Draw the coax end.

        :param jacket_color: Jacket color.
        :type jacket_color: :class:`~harness_designer.database.global_db.color.Color`

        :param shield_color: Braid color.
        :type shield_color: :class:`~harness_designer.database.global_db.color.Color`

        :param dielectric_color: Color of the insulation around the center
                                 conductor.
        :type dielectric_color: :class:`~harness_designer.database.global_db.color.Color`

        :param core_color: Color of the center conductor.
        :type core_color: :class:`~harness_designer.database.global_db.color.Color`
        """

        inner = _place(_single_wire(_Look(_rgb(dielectric_color), None, _rgb(core_color))),
                       _COAX_INNER_SCALE, _COAX_INNER_END)

        super().__init__('coax', _over(
            inner,
            _recolor(_layer('coax_shield'), _rgb(shield_color)), _layer('coax_shield_shadow'),
            _recolor(_layer('coax_jacket'), _rgb(jacket_color)), _layer('coax_jacket_shadow')))


class WireImage(_CableImage):
    """
    A single conductor: insulation, optional stripe and bare core.

    The same colors give the same image (see :class:`_CableImageMeta`).
    """

    @classmethod
    @_check_types.do
    def _cache_key(
        cls,
        primary_color: "_color.Color",
        stripe_color: _Union["_color.Color", None],
        core_color: "_color.Color"
    ) -> tuple:
        """
        Build the cache key from the color names.

        :param primary_color: Insulation color.
        :type primary_color: :class:`~harness_designer.database.global_db.color.Color`

        :param stripe_color: Stripe color, or ``None`` for no stripe.
        :type stripe_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :param core_color: Color of the bare conductor.
        :type core_color: :class:`~harness_designer.database.global_db.color.Color`

        :returns: The three color names.
        :rtype: tuple
        """

        return (_color_name(primary_color),
                _color_name(stripe_color),
                _color_name(core_color))

    @_check_types.do
    def __init__(
        self,
        primary_color: "_color.Color",
        stripe_color: _Union["_color.Color", None],
        core_color: "_color.Color"
    ):

        """
        Draw the wire.

        :param primary_color: Insulation color.
        :type primary_color: :class:`~harness_designer.database.global_db.color.Color`

        :param stripe_color: Stripe color, or ``None`` for no stripe.
        :type stripe_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :param core_color: Color of the bare conductor.
        :type core_color: :class:`~harness_designer.database.global_db.color.Color`
        """

        single = _single_wire(_Look(_rgb(primary_color),
                                    _rgb_or_none(stripe_color),
                                    _rgb(core_color)))

        super().__init__('wire', single)


class WireLoopImage(_CableImage):
    """
    The end view of a wire service loop, a ring of wire with a lead out.

    Unlike the other pictures this one is 200 x 200, not 400 x 100. The ring is
    three arcs, each a base layer, a stripe layer and a shadow layer
    (``loop_layer1`` to ``loop_layer9``, in that order). The same colors give the
    same image (see :class:`_CableImageMeta`).
    """

    @classmethod
    @_check_types.do
    def _cache_key(
        cls,
        primary_color: "_color.Color",
        stripe_color: _Union["_color.Color", None]
    ) -> tuple:
        """
        Build the cache key from the color names.

        :param primary_color: Insulation color.
        :type primary_color: :class:`~harness_designer.database.global_db.color.Color`

        :param stripe_color: Stripe color, or ``None`` for no stripe.
        :type stripe_color: :class:`~harness_designer.database.global_db.color.Color` | None

        :returns: The two color names.
        :rtype: tuple
        """

        return _color_name(primary_color), _color_name(stripe_color)

    @_check_types.do
    def __init__(
        self,
        primary_color: "_color.Color",
        stripe_color: _Union["_color.Color", None]
    ):
        """
        Draw the loop.

        :param primary_color: Insulation color.
        :type primary_color: :class:`~harness_designer.database.global_db.color.Color`

        :param stripe_color: Stripe color, or ``None`` for no stripe.
        :type stripe_color: :class:`~harness_designer.database.global_db.color.Color` | None
        """

        primary = _rgb(primary_color)
        stripe = _rgb_or_none(stripe_color)
        layers = []

        for first in (1, 4, 7):
            layers.append(_recolor(_layer(f'loop_layer{first}'), primary))

            if stripe is not None:
                layers.append(_recolor(_layer(f'loop_layer{first + 1}'), stripe))

            layers.append(_layer(f'loop_layer{first + 2}'))

        super().__init__('wire_loop', _over(*layers))


# The catalog has no colour for a coax / cable shield braid or for a coax
# dielectric, so these are used (the first one the colours table has).
_SHIELD_COLOR_NAMES = ('Silver', 'Gray')
_DIELECTRIC_COLOR_NAMES = ('White',)


@_check_types.do
def _named_color(
    colors_table,
    names: tuple[str, ...]
) -> _Union["_color.Color", None]:

    """
    Get the first of several color names that the colors table has.

    :param colors_table: The ``colors`` table.
    :type colors_table: :class:`~harness_designer.database.global_db.color.ColorsTable`

    :param names: Color names in order of preference.
    :type names: tuple[str, ...]

    :returns: The color, or ``None`` when the table has none of them.
    :rtype: :class:`~harness_designer.database.global_db.color.Color` | None
    """

    for name in names:
        try:
            return colors_table[name]
        except (KeyError, IndexError):
            continue

    return None


class ConductorImageRow(NamedTuple):
    """
    One conductor of a cable, with only what its picture needs.

    A catalog ``WireConductor`` has the same three attributes, so either can be a
    conductor of a :class:`WireImageRow`.
    """

    color_id: bytes
    """
    The colour of the conductor's insulation (a ``colors`` id).
    """

    stripe_color_id: bytes | None
    """
    The colour of its stripe; ``None`` or the "no color" id for none.
    """

    core_material_id: bytes | None
    """
    The plating of the metal (a ``platings`` id); ``None`` or the nil id for none.
    """


class WireImageRow(NamedTuple):
    """
    What :func:`build_image` needs to draw a catalog wire from a query.

    For a caller that has plain query results and no ``Wire`` row. The parts
    editor lists thousands of wires from a paged SQL query, and making a ``Wire``
    (and reading its conductors) for each would slow the list down, so the query
    also returns these values (the ids behind the name columns and the
    conductors, see :meth:`from_query`) and the list wraps them in this. The
    attribute names are those of ``Wire`` (``Wire.wire_type.name`` being
    ``wire_type_name``), so :func:`build_image` reads both the same way.
    """

    db: Any
    """
    The global database (it has the ``colors_table`` and 
    ``platings_table`` the ids are looked up in).
    """

    wire_type_name: str | None
    """
    The name of the wire type ("Wire", "Coaxial", "Ribbon").
    """

    num_conductors: int | None

    color_id: bytes | None
    """
    The jacket colour (a single wire's insulation); ``None`` 
    or the "no color" id for none.
    """

    stripe_color_id: bytes | None

    core_material_id: bytes | None

    shielded: bool

    tpi: float | None
    """
    Twists per inch; above 0 draws a twisted pair or triple.
    """

    conductors: tuple[ConductorImageRow, ...]
    """
    The conductors in order; empty for a single wire.
    """

    @staticmethod
    def parse_conductors(text: str | None) -> tuple[ConductorImageRow, ...]:
        """
        Parse the conductors text of the parts editor's query.

        The query makes one text per conductor,
        ``idx,hex(color_id),hex(stripe_color_id),hex(core_material_id)``, joined with
        ``;`` (``hex`` of a NULL is empty).

        :param text: The joined text; ``None`` or empty when the wire has no
                     conductors.
        :type text: str | None

        :returns: The conductors, sorted by ``idx``.
        :rtype: tuple[ConductorImageRow, ...]
        """

        if not text:
            return ()

        parsed = []

        for item in text.split(';'):
            idx, color, stripe, core = item.split(',')

            img_row = ConductorImageRow(bytes.fromhex(color) if color else None,
                                        bytes.fromhex(stripe) if stripe else None,
                                        bytes.fromhex(core) if core else None)
            parsed.append((int(idx), img_row))

        parsed.sort(key=lambda entry: entry[0])

        return tuple(conductor for _, conductor in parsed)

    @classmethod
    def from_query(
        cls,
        db: Any,
        wire_type_name: str | None,
        num_conductors: int | None,
        color_id: bytes | None,
        stripe_color_id: bytes | None,
        core_material_id: bytes | None,
        shielded: Any, tpi: float | None,
        conductors: str | None
    ) -> "WireImageRow":

        """
        Build a row from the columns of the parts editor's query.

        :param db: The global database.
        :type db: :class:`~harness_designer.database.global_db.bases.GLBTables`

        :param wire_type_name: ``wire_types.name`` of the wire.
        :type wire_type_name: str | None

        :param num_conductors: ``wires.num_conductors``.
        :type num_conductors: int | None

        :param color_id: ``wires.color_id``.
        :type color_id: bytes | None

        :param stripe_color_id: ``wires.stripe_color_id``.
        :type stripe_color_id: bytes | None

        :param core_material_id: ``wires.core_material_id``.
        :type core_material_id: bytes | None

        :param shielded: ``wires.shielded`` (0, 1 or ``None``).
        :type shielded: ~typing.Any

        :param tpi: ``wires.tpi``.
        :type tpi: float | None

        :param conductors: The conductors text, see :meth:`parse_conductors`.
        :type conductors: str | None

        :returns: The row.
        :rtype: :class:`WireImageRow`
        """

        return cls(db, wire_type_name, num_conductors, color_id, stripe_color_id,
                   core_material_id, bool(shielded), tpi,
                   cls.parse_conductors(conductors))


def _draw_wire(
    db: Any,
    wire_type_name: str | None,
    num_conductors: int | None,
    color_id: bytes | None,
    stripe_color_id: bytes | None,
    core_material_id: bytes | None,
    shielded: bool,
    tpi: float | None,
    conductors: Any
) -> _Union[Image, None]:

    """
    Choose and build the picture of a catalog wire from its values.

    The values are those of a ``Wire`` row or of a :class:`WireImageRow`. What is
    drawn:

    * "Ribbon" wire type: nothing, ribbon is not drawn yet.
    * "Coaxial" wire type: a :class:`CoaxImage`.
    * One unshielded conductor: a :class:`WireImage`.
    * Anything else is drawn from its conductors: a :class:`TwistedWireImage` when
      *tpi* is above 0 and there are at least two, else a :class:`CableImage`.

    A wire missing a color that the picture needs (no jacket color where one is
    shown, the "no color" id, an unset plating, no conductor rows) cannot be
    drawn.

    :param db: The global database, for its color and plating tables.
    :type db: :class:`~harness_designer.database.global_db.bases.GLBTables`

    :param wire_type_name: Name of the wire type.
    :type wire_type_name: str | None

    :param num_conductors: Number of conductors, ``None`` counting as one.
    :type num_conductors: int | None

    :param color_id: Jacket color id, or the insulation of a single wire.
    :type color_id: bytes | None

    :param stripe_color_id: Stripe color id of a single wire.
    :type stripe_color_id: bytes | None

    :param core_material_id: Plating id of the metal.
    :type core_material_id: bytes | None

    :param shielded: Whether the wire has a braid.
    :type shielded: bool

    :param tpi: Twists per inch.
    :type tpi: float | None

    :param conductors: The conductors, each with ``color_id``, ``stripe_color_id``
                       and ``core_material_id``.
    :type conductors: tuple[:class:`~harness_designer.database.global_db.wire_conductor.WireConductor`, ...] |
                      tuple[ConductorImageRow, ...] | list

    :returns: The image, or ``None`` when the wire cannot be drawn.
    :rtype: :class:`~harness_designer.image.Image` | None
    """

    # not at the top: keeps this module loadable on its own
    from ..database import id_generator as id_generator

    colors_table = db.colors_table
    platings_table = db.platings_table

    # a wire with no jacket / a conductor with no stripe
    no_color = id_generator.NO_COLOR_UUID.bytes

    # an unset plating; as a colour the nil id is Black, a real colour
    nil = id_generator.NIL_UUID.bytes

    def color_of(color_id_: bytes | None):
        """
        Look up a color by id.

        :param color_id_: Color id.
        :type color_id_: bytes | None

        :returns: The color, or ``None`` for ``None`` and the "no color" id.
        :rtype: :class:`~harness_designer.database.global_db.color.Color` | None
        """

        if color_id_ is None or color_id_ == no_color:
            return None

        return colors_table[color_id_]

    def core_of(core_id: bytes | None):
        """
        Look up the color of a plating by id.

        :param core_id: Plating id.
        :type core_id: bytes | None

        :returns: The color of the plating, or ``None`` when unset.
        :rtype: :class:`~harness_designer.database.global_db.color.Color` | None
        """

        if core_id is None or core_id == nil:
            return None

        return platings_table[core_id].color

    if wire_type_name == 'Ribbon':
        return None

    count = num_conductors or 1
    jacket = color_of(color_id)

    if wire_type_name == 'Coaxial':
        core = core_of(core_material_id)
        shield = _named_color(colors_table, _SHIELD_COLOR_NAMES)
        dielectric = _named_color(colors_table, _DIELECTRIC_COLOR_NAMES)

        if (
            jacket is None or
            core is None or
            shield is None or
            dielectric is None
        ):
            return None

        return CoaxImage(jacket, shield, dielectric, core)

    if count == 1 and not shielded:
        core = core_of(core_material_id)

        if jacket is None or core is None:
            return None

        return WireImage(jacket, color_of(stripe_color_id), core)

    # everything else needs the individual conductors
    wire_core = core_of(core_material_id)
    drawn = []

    for conductor in list(conductors)[:_MAX_CONDUCTORS]:
        base = color_of(conductor.color_id)
        core = core_of(conductor.core_material_id)

        if core is None:
            core = wire_core

        if base is None or core is None:
            return None

        drawn.append((base, color_of(conductor.stripe_color_id), core))

    if not drawn:
        return None

    shield = None

    if shielded:
        shield = _named_color(colors_table, _SHIELD_COLOR_NAMES)

        if shield is None:
            return None

    if len(drawn) >= 2 and tpi is not None and tpi > 0:
        return TwistedWireImage(drawn, jacket, shield)

    return CableImage(drawn, jacket, shield)


@_check_types.do
def _catalog_wire_image(wire: "_wire.Wire") -> _Union[Image, None]:
    """
    Build the picture of a catalog wire row (see :func:`_draw_wire`).

    :param wire: The catalog wire.
    :type wire: :class:`~harness_designer.database.global_db.wire.Wire`

    :returns: The image, or ``None`` when the wire cannot be drawn.
    :rtype: :class:`~harness_designer.image.Image` | None
    """

    return _draw_wire(wire._table.db, wire.wire_type.name, wire.num_conductors,   # NOQA
                      wire.color_id, wire.stripe_color_id, wire.core_material_id,
                      wire.shielded, wire.tpi, wire.conductors)


@_check_types.do
def _conductor_image(conductor) -> _Union[Image, None]:
    """
    Build the picture of one catalog conductor of a cable.

    A conductor is what the part of a lead is (see ``PJTWire.part``). It is drawn
    as a single wire in the conductor's color, stripe and core.

    :param conductor: The catalog conductor.
    :type conductor: :class:`~harness_designer.database.global_db.wire_conductor.WireConductor`

    :returns: The image, or ``None`` when it cannot be drawn (no color or no plating).
    :rtype: :class:`~harness_designer.image.Image` | None
    """

    return _draw_wire(conductor._table.db, None, 1, conductor.color_id, conductor.stripe_color_id,   # NOQA
                      conductor.core_material_id, False, None, [])


@_check_types.do
def _loop_image(wire: "_wire.Wire") -> _Union[Image, None]:
    """
    Build the picture of a wire service loop from its wire's colors.

    :param wire: The catalog wire the loop is made of.
    :type wire: :class:`~harness_designer.database.global_db.wire.Wire`

    :returns: The image, or ``None`` when the wire has no color.
    :rtype: :class:`~harness_designer.image.Image` | None
    """

    from ..database import id_generator as id_generator

    colors_table = wire._table.db.colors_table  # NOQA
    no_color = id_generator.NO_COLOR_UUID.bytes

    if wire.color_id is None or wire.color_id == no_color:
        return None

    stripe_id = wire.stripe_color_id
    stripe = None if (stripe_id is None or
                      stripe_id == no_color) else colors_table[stripe_id]

    return WireLoopImage(colors_table[wire.color_id], stripe)


@_check_types.do
def build_image(
    row: _Union["_wire.Wire", "_pjt_wire.PJTWire", "_pjt_wire_service_loop.PJTWireServiceLoop", "_wire_conductor.WireConductor", WireImageRow]
) -> _Union[Image, None]:

    """
    Get the wire picture for a database row.

    This is the one place a wire picture is asked for. What is made depends on
    the row:

    * A catalog ``Wire``: a :class:`WireImage`, :class:`TwistedWireImage`,
      :class:`CableImage` or :class:`CoaxImage`, as its wire type, conductors,
      ``tpi`` and shield call for (see :func:`_draw_wire`).
    * A project ``PJTWire``: the same for its catalog wire (``row.part``). The lead
      of a cable's conductor has the conductor as its part, drawn as a single wire
      in its colors.
    * A :class:`WireImageRow`: the same as a catalog wire, from plain query results.
    * A project ``PJTWireServiceLoop``: a :class:`WireLoopImage` in the colors of
      its catalog wire.
    * A catalog ``WireConductor`` on its own: a single wire in its colors (user's
      log, 2026-11-12: the circuit editor passes one).

    The image classes cache by how a wire looks (see :class:`_CableImageMeta`),
    so calling this for every row of a list costs a dictionary lookup per row
    after the first of each look.

    :param row: The row to draw.
    :type row: :class:`~harness_designer.database.global_db.wire.Wire` |
               :class:`~harness_designer.database.project_db.pjt_wire.PJTWire` |
               :class:`~harness_designer.database.project_db.pjt_wire_service_loop.PJTWireServiceLoop` |
               :class:`~harness_designer.database.global_db.wire_conductor.WireConductor` |
               :class:`WireImageRow`

    :returns: The image, or ``None`` when the row cannot be drawn (the caller then shows
              ``images.no_image``).
    :rtype: :class:`~harness_designer.image.Image` | None

    :raises TypeError: If *row* is none of the row types above.
    """

    # not at the top: the database packages import this one's package,
    # and this module has to stay loadable alone
    from ..database.global_db import wire as gl_wire
    from ..database.global_db import wire_conductor as gl_wire_conductor
    from ..database.project_db import pjt_wire, pjt_wire_service_loop

    if isinstance(row, WireImageRow):
        return _draw_wire(row.db, row.wire_type_name, row.num_conductors,
                          row.color_id, row.stripe_color_id, row.core_material_id,
                          row.shielded, row.tpi, row.conductors)

    if isinstance(row, gl_wire.Wire):
        return _catalog_wire_image(row)

    if isinstance(row, pjt_wire.PJTWire):
        part = row.part

        # the wire of a lead of a cable's conductor is that conductor, not a catalog wire
        if isinstance(part, gl_wire_conductor.WireConductor):
            return _conductor_image(part)

        return _catalog_wire_image(part)

    if isinstance(row, pjt_wire_service_loop.PJTWireServiceLoop):
        return _loop_image(row.part)

    # a catalog conductor of a cable on its own (what the part of a lead of a conductor is): the circuit editor asks for it
    if isinstance(row, gl_wire_conductor.WireConductor):
        return _conductor_image(row)

    raise TypeError(f'cannot draw a {type(row).__name__}: expected a Wire, a '
                    f'PJTWire, a PJTWireServiceLoop, a WireConductor or a WireImageRow')
