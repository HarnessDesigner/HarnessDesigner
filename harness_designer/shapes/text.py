# © 2025-2026 Kevin G. Schlosser

"""A string of cached character glyphs, rendered as one draw call per WORD.

Every character is tessellated once and kept as its own glyph VBO (see
:func:`build_chars`, id ``text glyph:<style>:<char>``). A ``Text`` splits its
string into words -- anything separated by a space -- and merges the glyph
meshes of each word into ONE mesh with its own VBO (id ``text word:<style>:
<word>``, made only if no VBO for that word exists yet), so a label costs a draw
call per word instead of one per character. A one-character word just uses its
glyph's VBO. The ``Text``'s own mesh (``vertices``/``data``/...) is the whole
string as it is drawn; it is never uploaded -- the word VBOs are what get drawn.

A ``Text`` owns no position/angle/scale of its own -- unlike a real
mesh VBO's *data*, a glyph layout never moves on its own account, only
because whatever object owns it (as its own ``_vbo``, see the
VBOHandlerBase-compatible interface below) moved. So a ``Text`` is
handed its owner's current position/angle/scale fresh on every single
``render()`` call (see that method's own docstring) -- there is
nothing to keep in sync between moves the way an explicit
``set_transform()`` call used to require.
"""

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Protocol, Union as _Union

import os
import time
import weakref
import numpy as np
import fontTools.ttLib

from .. import utils as _utils
from .. import ocp_ops as _ocp_ops
from ..geometry import angle as _angle
from ..geometry import point as _point
from ..gl import vbo as _vbo_handler
from .. import check_types as _check_types

if TYPE_CHECKING:
    from ..gl.shaders import program as _shader_program
    from ..gl.canvas_base import camera_base as _camera_base
    from ..objects.objectsvar import base_var as _base_var


# Neither of these comes from a font metric this harness has access to
# (OCCT's text builder doesn't hand out per-character advance width or
# kerning pairs) -- both are a flat approximation
# calibrated by comparing a handful of whole strings' own
# measured width against the sum of their individual characters' widths
# (typically landed in the 0.07-0.13 range per gap; a bare space glyph
# measures 0 width, since there's no ink to bound). Good enough for a
# legible schematic label, not typographically exact -- retune directly
# if particular letter pairs look visibly off once rendered.
INTER_CHAR_GAP = 0.09
SPACE_ADVANCE = 0.3

# Extra line spacing on top of a line's own raw glyph height (font_size=1.0
# basis, applied to CHARACTER_HEIGHT below) -- same hand-tuned multiple
# objects_schematic/housing.py's corner label used to stack its own
# separate Text-per-line instances before Text supported '\n' natively;
# centralized here now that it does, so every multi-line Text (not just
# that one hand-rolled case) uses the same line-height convention.
_LINE_HEIGHT_SCALE = 1.2

# char -> [None, entry_for_REGULAR(1), entry_for_BOLD(2),
#          entry_for_ITALIC(3), entry_for_BOLDITALIC(4)] -- indexed
# directly by FontStyle.value (1-4; index 0 is never used) so a caller
# never needs to translate the enum to a 0-based slot. Each populated
# entry is ``(vbo | None, Point(width, height, depth))`` -- vbo is None
# for a space (nothing to draw, just an advance). Point (not a plain
# tuple) so objects/text.py's Text can use its own dunder arithmetic
# directly against a glyph's own measured size.
_CHARS: dict[str, list] = {}

# Tallest glyph height across every character/style built by build_chars()
# (font_size=1.0 basis, same dims.y _build_char() measures per-character
# below) -- the one real character-height ratio this module can offer, for
# callers (objects_schematic/housing.py's Housing) that need to compute a
# text-driven layout size (e.g. cavity slot height) before any actual Text
# string exists to measure. Set once, during build_chars()'s preload pass.
CHARACTER_HEIGHT: float = 0.0

# Shared ``local_tilt`` (see Text.__init__) for every Text rendered in the
# schematic or peg-board view. Both views' locked cameras use world Z as
# screen-vertical, with -Z toward screen-top/+Z toward screen-bottom (see
# gl/canvas_schematic/canvas.py and gl/canvas_pegboard/canvas.py's own
# _set_view), while a Text's own raw glyph mesh has its height on Y,
# matching the axes OCCT builds text in and this application's own 3D
# view (world X=right, Y=up, Z=forward -- see gl/canvas_base/camera_base.py's
# _WORLD_UP) -- see _tessellate_char's own docstring for why the glyph mesh
# itself is never rotated to compensate. Every schematic/peg-board-view
# Text needs this passed at construction (not the 3D view, whose own
# world-up already matches the glyph's native Y-height with no tilt).
# -90 deg (not +90) so the glyph's own +Y (top of the text) ends up on
# the -Z side, matching -Z being screen-up in that locked camera.
# Confirmed 2026-09-11 (Kevin).
TOP_DOWN_TILT = _angle.Angle.from_euler(-90.0, 0.0, 0.0)

# --- Real, kerning-aware character advances -- read directly from the
# same font FILE OCCT itself resolves "Arial"+style to (see
# _font_metrics's own docstring), via fontTools -- a mature, pure-Python
# library built specifically for reading font tables, not the flat
# INTER_CHAR_GAP/SPACE_ADVANCE approximation above (still used as a
# fallback for a space, which has no glyph/no hmtx entry to read an
# advance from either way).
#
# An earlier attempt used OCP.Font.Font_FTFont.AdvanceX() (OCCT's own
# FreeType wrapper) directly -- fast, but its results didn't hold up:
# 'l' and 'i' are the same width in real Arial (confirmed independently
# via fontTools' own hmtx table below, both 0.2222), but AdvanceX gave
# 'l' the same *wide* value as 'e'/'n'/'a' (0.5562) while correctly
# giving 'i' the narrow one -- an internal inconsistency, not just
# imprecision, that pointed at a binding issue rather than a real font-
# metric result. fontTools' hmtx/kern values were checked against known
# real Arial metrics directly and are unambiguously correct.

_FontMetrics = tuple  # (advance: dict[str, float], kern: dict[tuple[str, str], float])
_FONT_METRICS: dict = {}


@_check_types.do
def _font_metrics(style: int) -> tuple[dict[str, float], dict[tuple[str, str], float]]:
    r"""
    Load a font style's advance widths and kerning into the metrics table.

    The pair stored is ``(advance, kern)``: ``advance[char]`` is that character's
    unkerned advance width, ``kern[(char, next_char)]`` a kerning delta (added to
    ``advance[char]``) present only for the -- sparse, 909 pairs for the whole font
    -- pairs the font actually defines a correction for. Both are normalized to
    the font_size=1.0 baseline (divided by the font's own ``unitsPerEm``).

    They are loaded from the exact same font file OCCT's own font manager resolves
    that style to (:func:`~harness_designer.ocp_ops.font_file_path`: "Arial" is
    ``C:\WINDOWS\Fonts\arial.ttf``/``arialbd.ttf``/etc on Windows). Reading that
    path, rather than a font found by some other lookup, is what keeps this in
    sync with what is actually rendered.

    :param style: The ``FontStyle.value`` of the style.
    :type style: int

    :returns: The pair, which is also kept in ``_FONT_METRICS[style]``; the font
              file is only read the first time.
    :rtype: tuple[dict[str, float], dict[tuple[str, str], float]]
    """

    if style in _FONT_METRICS:
        return _FONT_METRICS[style]

    path = _ocp_ops.font_file_path(_ocp_ops.FontStyle(style))

    font = fontTools.ttLib.TTFont(path)
    units_per_em = float(font['head'].unitsPerEm)  # NOQA
    hmtx = font['hmtx']
    cmap = font.getBestCmap()

    @_check_types.do
    def _glyph_name(char_: str) -> str | None:
        """
        The font's glyph name for a character.

        :param char_: A single character.
        :type char_: str

        :returns: The glyph name, or ``None`` if the font has no mapping for it.
        :rtype: str or None
        """

        return cmap.get(ord(char_))

    advance_widths: dict[str, float] = {}

    chars = (
        ' \n'
        'abcdefghijklmnopqrstuvwxyz'
        'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        '0123456789'
        '.,;:!?()[]{}\'"-_=+/\\*&^%$#@~`|<>'
    )

    for char in chars:
        if char in (' ', '\n'):
            continue

        gname = _glyph_name(char)
        if gname is not None:
            advance_widths[char] = hmtx[gname][0] / units_per_em

    kern: dict[tuple[str, str], float] = {}
    if 'kern' in font:
        name_to_char = {_glyph_name(c): c for c in chars if c not in (' ', '\n')}

        for table in font['kern'].kernTables:
            for (g1, g2), value in table.kernTable.items():
                c1 = name_to_char.get(g1)
                c2 = name_to_char.get(g2)

                if c1 is not None and c2 is not None:
                    kern[(c1, c2)] = value / units_per_em

    result = (advance_widths, kern)
    _FONT_METRICS[style] = result
    return result


# Bump whenever _tessellate_char's tessellation parameters (deflection
# settings, alignment/centering rule) or the cache file's own layout
# change -- a mismatch means the cache on disk was written by different
# logic than what's running now, so it's discarded and rebuilt rather
# than trusted.
_GLYPH_CACHE_VERSION = 2


@_check_types.do
def _glyph_cache_path() -> str:
    """
    The on-disk path of the glyph cache file.

    :returns: ``<appdata>/glyph_cache.hdm``.
    :rtype: str
    """

    return os.path.join(_utils.get_appdata(), f'glyph_cache{_utils.HDM_EXTENSION}')


@_check_types.do
def _load_glyph_cache() -> dict | None:
    """
    Load every glyph tessellated and cached on disk by an earlier run.

    A cache file written before the ``.hdm`` format is upgraded in place first.

    :returns: ``{(char, style_value): (packed, count, aabb, obb, width, height,
              center_y)}``, or ``None`` if there is no cache file yet, it is
              unreadable, or it was written by an incompatible version (see
              ``_GLYPH_CACHE_VERSION``). ``None`` means every glyph needs full
              OCCT tessellation this run.
    :rtype: dict or None
    """

    path = _glyph_cache_path()

    try:
        # a cache written before the .hdm format is upgraded in place
        _utils.migrate_hdm(path)

        if not os.path.exists(path):
            return None

        data = _utils.load_hdm_arrays(path)

        if int(data['version'][0]) != _GLYPH_CACHE_VERSION:
            return None

        result = {}
        for char_code, style in data['keys']:
            char_code = int(char_code)
            style = int(style)
            prefix = f'{style}_{char_code}_'
            meta = data[prefix + 'meta']

            result[(chr(char_code), style)] = (
                data[prefix + 'packed'], int(meta[0]),
                data[prefix + 'aabb'], data[prefix + 'obb'],
                float(meta[1]), float(meta[2]), float(meta[3]))

        return result
    except Exception:  # NOQA -- any read/format problem just means rebuild
        return None


@_check_types.do
def _save_glyph_cache(entries: dict) -> None:
    """
    Write tessellated glyphs to disk as a single ``.hdm`` file.

    The next launch can then skip OCCT entirely for every glyph gathered this run
    (see :func:`_load_glyph_cache`). The file is written to a temporary file and
    moved into place with ``os.replace``, so a run interrupted mid-save never
    leaves a corrupt or partial cache file behind. Nothing is written when there
    are no entries.

    :param entries: ``{(char, style_value): (packed, count, aabb, obb, width,
                    height, center_y)}``.
    :type entries: dict
    """

    if not entries:
        return

    arrays = {'version': np.array([_GLYPH_CACHE_VERSION], dtype=np.int64)}
    keys = []

    for (char, style), (packed, count, aabb, obb, width, height, center_y) in entries.items():
        char_code = ord(char)
        keys.append((char_code, style))
        prefix = f'{style}_{char_code}_'

        arrays[prefix + 'packed'] = packed
        arrays[prefix + 'aabb'] = aabb
        arrays[prefix + 'obb'] = obb
        arrays[prefix + 'meta'] = np.array(
            [count, width, height, center_y], dtype=np.float64)

    arrays['keys'] = np.array(keys, dtype=np.int64)

    _utils.save_hdm_arrays(_glyph_cache_path(), arrays)


@_check_types.do
def _tessellate_char(char: str, depth: float, style: _ocp_ops.FontStyle) -> tuple[np.ndarray, int, np.ndarray, np.ndarray, float, float, float]:
    """
    Build a character's mesh with OCCT and tessellate it.

    This is the slow, OCCT-bound half of building one glyph, split out from
    :func:`_build_char` so a disk-cached result (see :func:`_load_glyph_cache`)
    can skip straight to VBO creation without ever reaching this. It does not
    handle ``' '`` (no geometry to tessellate at all) -- callers check for that
    themselves.

    :param char: The character to build.
    :type char: str

    :param depth: Extrusion depth along Z.
    :type depth: float

    :param style: Font style to render with.
    :type style: :class:`~harness_designer.ocp_ops.FontStyle`

    :returns: ``(packed, count, aabb, obb, width, height, center_y)``.
    :rtype: tuple[:class:`numpy.ndarray`, int, :class:`numpy.ndarray`,
            :class:`numpy.ndarray`, float, float, float]
    """

    # The font's own axes are left untouched here -- character-width X
    # stays X, character-height stays Y, extrusion stays Z. That already
    # matches this application's own 3D view (world X=right, Y=up,
    # Z=forward -- see gl/canvas_base/camera_base.py's _WORLD_UP), so a
    # Text needs no rotation of its own glyph meshes to stand upright
    # there. A view whose own screen-vertical is a different world axis
    # (schematic/pegboard, whose locked cameras use world Z as
    # screen-vertical -- see gl/shaders/schematic2d.py's own top-down
    # projection comment) compensates for that itself, via Text's own
    # ``local_tilt`` (see Text.__init__) -- not by rotating the glyph
    # mesh here, which would then be wrong for the 3D view instead.
    vertices, faces = _ocp_ops.build_text_mesh(
        char, 1.0, depth, font_style=style,
        text_align=(_ocp_ops.TextAlign.LEFT, _ocp_ops.TextAlign.BOTTOM),
        lin_deflection=0.01, ang_deflection=0.5)

    # Only Z (depth, the extrusion axis) is centered on the mesh's own
    # true vertex centroid, so it sits symmetric about local Z=0 the
    # same as every other piece of the housing. X (character width) and
    # Y (character height) are both deliberately left untouched, at
    # the LEFT/BOTTOM-alignment reference -- real font-
    # metric references (left side-bearing, baseline), not a bounding
    # box or a vertex centroid. Both of the latter are shape-dependent,
    # so they land somewhere different for every character (measured:
    # the Y mismatch alone ran 0 to ~40% of a glyph's own height) --
    # exactly why characters centered that way, then placed at a shared
    # string-local X/Y, read with their left edges and their bottoms
    # both out of line with each other. A font's own LEFT/BOTTOM
    # reference is the one X/Y pair every character in it actually
    # shares, and leaving it alone also preserves the characters that
    # are *supposed* to sit differently -- a comma hanging below the
    # baseline, an italic lead-in -- which any uniform "align every
    # edge" rule would break just as badly, the other direction.
    centroid = vertices.mean(axis=0)
    centroid[0] = 0.0
    centroid[1] = 0.0
    vertices = vertices - centroid

    # Measured from the actual tessellated mesh's own extent (post-
    # centering), not a separate bounding-box query on the solid -- this
    # *is* the geometry that gets rendered (at the coarsened deflection
    # settings above), so its own vertex bounds are the true size, not
    # an analytic approximation of it.
    min_y = float(vertices[:, 1].min())
    max_y = float(vertices[:, 1].max())
    width = float(vertices[:, 0].max() - vertices[:, 0].min())
    height = max_y - min_y

    # This glyph's own true vertical center, as an offset from the
    # baseline (Y=0 -- see the centering comment above) -- distinct
    # from `height`, which is just the total span and says nothing
    # about how much of it sits above vs. below the baseline. Currently
    # unused (see Text.center_y's own docstring).
    center_y = (min_y + max_y) / 2.0

    packed, count = _utils.compute_normals(vertices, faces)

    unpacked_verts = packed[:count * 3].reshape(-1, 3)
    aabb1, aabb2 = _utils.compute_aabb(unpacked_verts)
    aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
    obb = _utils.compute_obb(aabb1, aabb2)

    return packed, count, aabb, obb, width, height, center_y


@_check_types.do
def _glyph_id(char: str, style: int) -> str:
    """
    The VBO id of a character's glyph at a style.

    :param char: The character.
    :type char: str

    :param style: The ``FontStyle.value`` of the style.
    :type style: int

    :returns: ``text glyph:<style>:<char>``.
    :rtype: str
    """

    return f'text glyph:{style}:{char}'


@_check_types.do
def _word_id(word: str, style: int) -> str:
    """
    The VBO id of a word at a style.

    The style is part of it -- the same letters in bold and regular are different
    meshes.

    :param word: The word.
    :type word: str

    :param style: The ``FontStyle.value`` of the style.
    :type style: int

    :returns: ``text word:<style>:<word>``.
    :rtype: str
    """

    return f'text word:{style}:{word}'


@_check_types.do
def _build_char(char: str, depth: float, style: _ocp_ops.FontStyle,
                tessellated: tuple | None = None) -> tuple[_Union["_vbo_handler.VBOHandlerBase", None], "_point.Point", float]:
    """
    Build the glyph entry of one character, creating its VBO.

    A space gets no VBO and an advance of :data:`SPACE_ADVANCE`; a newline gets no
    VBO and no advance.

    :param char: The character.
    :type char: str

    :param depth: Extrusion depth along Z.
    :type depth: float

    :param style: Font style to render with.
    :type style: :class:`~harness_designer.ocp_ops.FontStyle`

    :param tessellated: Result of :func:`_tessellate_char` (a disk cache hit, or
                        already computed by the caller this run). It is used as-is,
                        skipping the slow OCCT work; VBO creation (which needs a
                        live GL context, unlike tessellation) always happens here.
    :type tessellated: tuple or None

    :returns: ``(vbo, dims, center_y)``; ``vbo`` is ``None`` for a space or
              newline, and ``dims`` holds width, height and depth.
    :rtype: tuple[:class:`~harness_designer.gl.vbo.VBOHandlerBase` or None,
            :class:`~harness_designer.geometry.point.Point`, float]
    """

    if char == ' ':
        return None, _point.Point(SPACE_ADVANCE, 0.0, depth), 0.0

    if char == '\n':
        # No ink, no horizontal advance of its own -- Text.__init__
        # special-cases '\n' for the actual line-break layout (reset
        # cursor, move to the next line) before it ever reaches here, so
        # this entry only exists for callers that look a glyph up
        # generically (_entry/_get/center_y) rather than through that
        # per-character layout loop.
        return None, _point.Point(0.0, 0.0, depth), 0.0

    if tessellated is None:
        tessellated = _tessellate_char(char, depth, style)

    packed, count, aabb, obb, width, height, center_y = tessellated
    vbo = _vbo_handler.PooledVBOHandler(
        _glyph_id(char, style.value), packed, count, aabb=aabb, obb=obb,
        arena_kind=_vbo_handler.VBO_TYPE_PRIMITIVE)

    return vbo, _point.Point(width, height, depth), center_y


@_check_types.do
def build_chars(mainframe: "_ui.MainFrame", on_progress: Callable[[int, int], None] | None = None) -> None:
    """
    Build and cache every keyboard character's glyph in every font style.

    Every later :class:`Text` then hits an already uploaded VBO instead of
    triggering a fresh OCCT call. Call once, before constructing any Text (see
    ``shapes.cache_primitives``). This also loads the font metrics and sets
    ``CHARACTER_HEIGHT``.

    Each glyph's tessellated mesh (the actual slow part -- see
    :func:`_tessellate_char`) is also cached to disk, across app launches, as a
    single ``.hdm`` file (see :func:`_load_glyph_cache` and
    :func:`_save_glyph_cache`): the first run after a cache miss (first ever
    launch, or ``_GLYPH_CACHE_VERSION`` bumped) still does the full OCCT
    tessellation for every glyph and writes the result to disk once at the end;
    every later launch loads that file instead and skips OCCT entirely (VBO upload
    still happens fresh every launch -- that needs a live GL context, and was
    never the slow part). A one-line summary of where the time went (total, how
    much of that was spent in OCCT tessellation, and whether the disk cache was
    used) is logged through the mainframe's own logger.

    Runs on a task thread (see ``ui/mainframe.py``'s ``_open_project``), where
    ``with mainframe.editor3d.context`` does nothing: the thread has a context of
    its own that shares the canvases' buffers.

    :param mainframe: Mainframe supplying the GL context and the logger.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param on_progress: If given, called as ``on_progress(done, total)`` -- once
                        with ``done=0`` before any glyph is built (so a caller can
                        initialize a progress bar against the real total), then
                        once more after each (character, style) glyph finishes.
    :type on_progress: Callable[[int, int], None] or None
    """

    chars = (
        ' \n'
        'abcdefghijklmnopqrstuvwxyz'
        'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        '0123456789'
        '.,;:!?()[]{}\'"-_=+/\\*&^%$#@~`|<>'
    )

    styles = (
        _ocp_ops.FontStyle.REGULAR,
        _ocp_ops.FontStyle.BOLD,
        _ocp_ops.FontStyle.ITALIC,
        _ocp_ops.FontStyle.BOLDITALIC
    )

    for style in styles:
        _font_metrics(style.value)

    global CHARACTER_HEIGHT

    total = len(chars) * len(styles)
    done = 0

    if on_progress is not None:
        on_progress(done, total)

    cache = _load_glyph_cache()
    to_save = {} if cache is None else None

    tessellate_time = 0.0
    build_start = time.perf_counter()

    for char in chars:
        entry = _CHARS.setdefault(char, [None, None, None, None, None])

        with mainframe.editor3d.context:
            for style in styles:
                tessellated = None

                if char not in (' ', '\n'):
                    if cache is not None:
                        tessellated = cache.get((char, style.value))

                    if tessellated is None:
                        t0 = time.perf_counter()
                        tessellated = _tessellate_char(char, 1.0, style)
                        tessellate_time += time.perf_counter() - t0

                        if to_save is not None:
                            to_save[(char, style.value)] = tessellated

                built = _build_char(char, 1.0, style, tessellated=tessellated)
                entry[style.value] = built

                _, dims, _center_y = built
                CHARACTER_HEIGHT = max(CHARACTER_HEIGHT, dims.y)

                done += 1
                if on_progress is not None:
                    on_progress(done, total)

    total_time = time.perf_counter() - build_start

    if to_save:
        _save_glyph_cache(to_save)

    if cache is not None:
        status = 'loaded from disk cache'
    elif to_save:
        status = 'no disk cache found -- tessellated fresh, wrote one for next launch'
    else:
        status = 'disk cache write skipped (nothing tessellated)'

    mainframe.logger.info(
        f'glyphs: {total_time:.3f}s total for {total} glyphs '
        f'({tessellate_time:.3f}s in OCCT tessellation) -- {status}')


@_check_types.do
def _billboard_matrices(positions: np.ndarray, camera_pos: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    One cylindrical camera-facing rotation matrix per position.

    "Cylindrical" billboarding (stays upright against world Y, never rolls with
    the camera) is used rather than full spherical facing, which would tip labels
    this way and that as the camera moves above and below and read as arbitrarily
    tilted text -- exactly what an earlier, two-orientation (front/back flip)
    approach looked like near its own flip boundary.

    World Y degenerates (cross product near 0) whenever the camera looks close to
    straight down or up at a given position -- not a rare corner case: a rotation
    rings protractor label on a ring that lies flat (the Y-axis ring's own plane)
    hits this constantly in the schematic and pegboard views (permanently
    top-down) and near it in the 3D view whenever the camera orbits close to
    overhead. Three earlier approaches, in order, each traded one problem for
    another:

    * A fixed "is it below some threshold" cutoff leaves a transitional band just
      above the threshold where the cross product, while technically nonzero, is
      still small enough that normalizing it is numerically unstable.
    * Unconditionally picking whichever of World Y or World Z gives the larger
      cross product fixes that, but switches reference axis wherever the two
      happen to be equal -- a 45 degree wide locus that has nothing to do with
      either axis actually being degenerate. Since Y and Z are perpendicular,
      crossing that boundary flips "right" (and the rendered rotation) by up to 90
      degrees in one discrete jump, and which rows sit on which side of it shifts
      with camera angle and distance -- exactly the "some labels are about 90
      degrees off, and which ones changes as I move the camera" symptom.
    * Blending smoothly from World Y toward World Z as the forward vector
      approaches the pole sounds like it should avoid both, but a dense numeric
      sweep showed it doesn't: for azimuths where the blend path itself happens to
      sweep close to the forward vector's own direction, the cross product still
      gets small mid-blend -- same instability, just relocated.

    A single fixed reference axis genuinely cannot stay non-degenerate at its own
    pole (the same fact as "you can't comb a hairy ball flat" -- a real
    topological singularity, not a bug to be engineered away). The pragmatic,
    standard fix (also what most engines' look-at and billboard code does) is a
    plain threshold swap with the threshold pushed very tight -- it confines the
    unavoidable singularity to a cone within about 2.5 degrees of true vertical,
    rather than the roughly 25 degree band the smoothstep version above turned out
    to still have.

    :param positions: ``(N, 3)`` world positions to face the camera from.
    :type positions: :class:`numpy.ndarray`

    :param camera_pos: World position of the camera.
    :type camera_pos: :class:`numpy.ndarray`

    :returns: ``(matrices, safe)``: ``(N, 3, 3)`` float32 rotation matrices and a
              boolean mask that is False for any row sitting exactly at the camera
              position, with no direction to face at all (callers leave such a row
              as it already was).
    :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]
    """

    to_camera = camera_pos - positions
    dist = np.linalg.norm(to_camera, axis=1)

    safe = dist >= 1e-9
    forward = np.zeros_like(to_camera)
    forward[safe] = to_camera[safe] / dist[safe, None]

    n = len(positions)
    world_up = np.array([0.0, 1.0, 0.0])
    # forward @ world_up, but world_up is the fixed unit vector [0, 1, 0]
    # -- the dot product against it is just forward's own Y column, no
    # multiply-and-sum (let alone a BLAS dispatch for a matrix-vector
    # product) required at all.
    dot_y = np.abs(forward[:, 1])
    near_pole = dot_y > 0.999

    up_reference = np.tile(world_up, (n, 1))
    up_reference[near_pole] = [0.0, 0.0, 1.0]

    right = np.cross(up_reference, forward)
    right_norm = np.linalg.norm(right, axis=1)
    right_norm = np.where(right_norm < 1e-9, 1.0, right_norm)
    right = right / right_norm[:, None]
    true_up = np.cross(forward, right)

    matrices = np.stack([right, true_up, forward], axis=-1).astype(np.float32)
    return matrices, safe


class CameraTrackedOwner(Protocol):
    """
    What a camera-tracked text owner must expose (the 3D notes do).

    This is a typing protocol. An owner needs a ``position``; one whose bounds are
    tracked also needs the ``_obb``, ``_aabb`` and ``_vbo`` attributes and
    :meth:`refresh_canvas_registration`.
    """

    _obb: np.ndarray
    _aabb: np.ndarray
    _vbo: Any

    @_check_types.do
    def refresh_canvas_registration(self) -> None:
        """
        Make the canvas capture the owner's current bounds arrays again.
        """

        ...


class _CameraTrackingArena:
    """
    Growable, view-backed OBB/AABB storage for camera-tracking texts.

    Registering a text's owner here (see :meth:`register`) hands the *owner* (the
    ``objectsvar.base_var.BaseVar`` the :class:`Text` is set as its own ``_vbo``
    on -- e.g. ``objects_3d.note.Note``) a VIEW into this arena's own buffers as
    its real ``_obb``/``_aabb``, not a copy -- basic (single integer) numpy
    indexing of a shared buffer is a real view, sharing memory, unlike
    ``np.array([arr1, arr2, ...])`` (which always copies regardless of the inputs
    already being ndarrays). That is what lets :meth:`update` recompute every
    tracked text's rotation AND write the resulting world OBB/AABB straight into
    every tracked owner's own attribute simultaneously, in one vectorized pass,
    with zero per-note Python loop on this -- the expensive, frequent (fires on
    every camera move) -- side. A harness can carry 1000+ notes (one at nearly
    every splice), so that distinction is the difference between this scaling flat
    and degrading linearly with note count on every camera drag.

    IMPORTANT: reassigning an owner's ``_obb``/``_aabb`` to a new array
    (registering, an owner's own disable path, and the growth fixup below all do
    this) is only safe because each one also calls the owner's own
    ``refresh_canvas_registration()`` right after -- a duck-typed hook (see
    ``objects_3d.note.Note`` for the concrete implementation) that removes the
    owner from its canvas and immediately re-adds it.
    ``gl.canvas_base.canvas_base.CanvasBase.add_object`` captures a live reference
    to an object's own ``_obb``/``_aabb`` exactly once, the moment it is added to
    the scene, and holds onto that same array forever afterward for its own
    culling (it never re-reads the ``.obb``/``.aabb`` property again) -- so
    swapping either array's identity without also refreshing that captured
    reference would permanently disconnect the object from its own culling entry,
    silently, for the rest of its life. Remove and re-add is a comparatively
    expensive (linear scan) operation, and (per the user who caught this) does not
    itself trigger a canvas repaint, so there is nothing to even flicker -- either
    way, it is rare enough (the two user-triggered lock/unlock toggle points, plus
    an occasional arena growth) to not matter, never happening on the frequent,
    camera-move-driven path this class's batching exists for.

    A CPU-only buffer like this one has none of the reasons of the vertex arena in
    ``gl/vbo.py`` to ever compact holes back together -- an unused row here costs
    nothing the way GPU buffer fragmentation would -- so this only ever grows,
    tracking a plain free list for reuse.

    Growing (reallocating bigger and copying old rows across) DOES invalidate
    every existing view -- the canvas captured the actual array *object*, not a
    row index, so this needs the exact same refresh-the-canvas-registration
    treatment as registering and disabling, not just a silent pointer swap -- so
    it also walks every still-live owner, reassigns its ``_obb``/``_aabb`` to a
    view into the new buffers, and refreshes each one's canvas registration in
    turn. An O(N) fixup, but one that only happens on the rare occasions the arena
    actually grows (a couple of doublings covers 1000+ notes), never on a routine
    camera-move update.
    """

    _INITIAL_CAPACITY = 256
    _GROWTH_FACTOR = 2

    @_check_types.do
    def __init__(self):
        """
        Create the empty arena with its initial capacity.
        """

        self._capacity = 0
        self._obb: np.ndarray | None = None
        self._aabb: np.ndarray | None = None
        self._local_obb: np.ndarray | None = None
        self._local_aabb_corners: np.ndarray | None = None
        self._owners: list = []
        self._has_bounds: list = []
        self._free: list = []
        self._grow(self._INITIAL_CAPACITY)

    @_check_types.do
    def _grow(self, capacity: int) -> None:
        """
        Reallocate the buffers at a larger capacity.

        Existing rows are copied, every live bounds-tracked owner is repointed at the
        new buffers and has its canvas registration refreshed, and the new rows are
        added to the free list.

        :param capacity: New number of rows.
        :type capacity: int
        """

        old_capacity = self._capacity

        obb = np.zeros((capacity, 8, 3), dtype=np.float32)
        aabb = np.zeros((capacity, 2, 3), dtype=np.float32)
        local_obb = np.zeros((capacity, 8, 3), dtype=np.float32)
        local_aabb_corners = np.zeros((capacity, 8, 3), dtype=np.float32)

        if self._obb is not None:
            obb[:old_capacity] = self._obb
            aabb[:old_capacity] = self._aabb
            local_obb[:old_capacity] = self._local_obb
            local_aabb_corners[:old_capacity] = self._local_aabb_corners

        self._obb = obb
        self._aabb = aabb
        self._local_obb = local_obb
        self._local_aabb_corners = local_aabb_corners

        for row, owner_ref in enumerate(self._owners):
            if owner_ref is None or not self._has_bounds[row]:
                continue

            owner = owner_ref()
            if owner is None:
                continue

            owner._obb = self._obb[row]  # NOQA
            owner._aabb = self._aabb[row]  # NOQA

            owner.refresh_canvas_registration()

        self._owners.extend([None] * (capacity - old_capacity))
        self._has_bounds.extend([False] * (capacity - old_capacity))
        self._free.extend(range(old_capacity, capacity))
        self._capacity = capacity

    def register(self, owner: "CameraTrackedOwner", local_obb: np.ndarray | None = None,
                 local_aabb: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray] | None:
        """
        Claim a row for an owner and include it in every future update.

        The owner only strictly needs a real ``.position``. The bounds are optional
        and gated on ``local_obb`` and ``local_aabb`` both being given (there is no
        meaningful "OBB but no AABB" case). A full ``objectsvar.base_var.BaseVar``
        (e.g. ``objects_3d.note.Note``) gets its world OBB/AABB tracked and written
        back too; the caller must assign the returned views onto ``owner._obb`` and
        ``owner._aabb`` itself (followed by a refresh of the owner's canvas
        registration). Something with no real geometry of its own (e.g. a rotation
        rings protractor label, which has no OBB/AABB or canvas entry and only wants
        its facing angle kept live) registers without them and just gets its rotation
        computed in the same batched pass (see :meth:`update`).

        :param owner: Object whose text is to face the camera. Only a weak reference
                      to it is kept.
        :type owner: :class:`CameraTrackedOwner`

        :param local_obb: The text's local oriented bounding box, or ``None``.
        :type local_obb: :class:`numpy.ndarray` or None

        :param local_aabb: The text's local ``(min, max)`` bounding box, or ``None``.
        :type local_aabb: :class:`numpy.ndarray` or None

        :returns: ``(obb_view, aabb_view)`` into the arena's buffers, or ``None`` when
                  no bounds are tracked.
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`] or None
        """

        if not self._free:
            self._grow(self._capacity * self._GROWTH_FACTOR)

        row = self._free.pop()
        self._owners[row] = weakref.ref(owner)

        has_bounds = local_obb is not None and local_aabb is not None
        self._has_bounds[row] = has_bounds

        if not has_bounds:
            return None

        self._local_obb[row] = local_obb
        self._local_aabb_corners[row] = _utils.compute_obb(
            _point.Point(*local_aabb[0]), _point.Point(*local_aabb[1]))

        if owner._obb is not None:
            self._obb[row] = owner._obb
        if owner._aabb is not None:
            self._aabb[row] = owner._aabb

        return self._obb[row], self._aabb[row]

    @_check_types.do
    def unregister(self, owner: "CameraTrackedOwner") -> bool:
        """
        Release an owner's row back to the free list.

        :param owner: Object that was registered.
        :type owner: :class:`CameraTrackedOwner`

        :returns: Whether the row was tracking real OBB/AABB, so the caller knows it
                  must give the owner independent ``_obb``/``_aabb`` arrays again.
                  ``False`` if the owner was never registered or already released.
        :rtype: bool
        """

        for row, owner_ref in enumerate(self._owners):
            if owner_ref is not None and owner_ref() is owner:
                had_bounds = self._has_bounds[row]
                self._owners[row] = None
                self._has_bounds[row] = False
                self._free.append(row)
                return had_bounds

        return False

    @_check_types.do
    def update(self, camera: "_camera_base.CameraBase") -> None:
        """
        Recompute every tracked text's camera-facing angle in one batched pass.

        The rotation math covers every registered row whether or not it tracks
        bounds -- it doesn't care, and running it uniformly is simpler than splitting
        the batch in two first. Only the world-space OBB/AABB write-back is limited to
        bounds-tracked rows. It writes straight into the arena, and since every such
        owner's ``_obb``/``_aabb`` is a view into these exact rows, that updates all of
        them with no per-note Python loop on this side. Reading each owner's current
        position first is still an unavoidable per-note gather (``Point`` objects are
        not arena-backed the way the bounds are), but a plain read is far cheaper than
        either the matrix math or a per-note scatter write.

        It also lazily prunes any row whose owner (or the owner's ``Text``) has gone
        away without ever calling :meth:`unregister` -- cheap insurance, not the
        primary cleanup path.

        :param camera: Camera the texts are to face.
        :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`
        """

        rows = []
        owners = []
        texts = []

        for row, owner_ref in enumerate(self._owners):
            if owner_ref is None:
                continue

            owner = owner_ref()
            if owner is None or owner._vbo is None:
                self._owners[row] = None
                self._has_bounds[row] = False
                self._free.append(row)
                continue

            rows.append(row)
            owners.append(owner)
            texts.append(owner._vbo)  # NOQA

        if not rows:
            return

        positions = np.array([o.position.as_numpy for o in owners], dtype=np.float64)
        camera_pos = camera.position.as_numpy.astype(np.float64)

        matrices, safe = _billboard_matrices(positions, camera_pos)

        positions_f32 = positions.astype(np.float32)[:, None, :]

        # Only bounds-tracked rows (unlocked notes) need the 8-corner
        # OBB/AABB einsum contraction below -- an angle-only row (a
        # tracked Text with no bounds of its own) only ever needs its own
        # facing angle, from `matrices` below, which every row gets
        # regardless. Filtering first, instead of
        # always contracting local_obb/local_aabb_corners for every row
        # and discarding the all-zero result for angle-only ones, turns
        # the actual matrix contraction from O(all rows) into O(bounds-
        # tracked rows).
        bound_positions = [idx for idx, row in enumerate(rows) if self._has_bounds[row]]

        if bound_positions:
            bound_rows = [rows[idx] for idx in bound_positions]

            local_obb = self._local_obb[bound_rows]
            local_aabb_corners = self._local_aabb_corners[bound_rows]
            bound_matrices = matrices[bound_positions]
            bound_positions_f32 = positions_f32[bound_positions]

            world_obb = np.einsum('nij,nkj->nki', bound_matrices, local_obb) + bound_positions_f32
            world_aabb_corners = np.einsum(
                'nij,nkj->nki', bound_matrices, local_aabb_corners) + bound_positions_f32

            for out_idx, idx in enumerate(bound_positions):
                if not safe[idx]:
                    continue

                row = rows[idx]
                self._obb[row] = world_obb[out_idx]
                self._aabb[row][0] = world_aabb_corners[out_idx].min(axis=0)
                self._aabb[row][1] = world_aabb_corners[out_idx].max(axis=0)

        for idx, row in enumerate(rows):
            if not safe[idx]:
                continue

            texts[idx]._tracking_angle = _angle.Angle.from_matrix(matrices[idx])  # NOQA


_tracking_arena = _CameraTrackingArena()


@_check_types.do
def update_camera_tracking(camera: "_camera_base.CameraBase") -> None:
    """
    Turn every camera-tracking text to face the camera.

    See :meth:`_CameraTrackingArena.update`. Bind this to a 3D camera's own
    ``position`` (see ``gl.canvas_3d.canvas.Canvas.initializeGL``) so it fires
    automatically on every camera move, regardless of which movement method
    actually caused it.

    :param camera: Camera the texts are to face.
    :type camera: :class:`~harness_designer.gl.canvas_base.camera_base.CameraBase`
    """

    _tracking_arena.update(camera)


class Text:
    """
    A string of cached character glyphs, drawn one VBO per word.

    The glyphs must already be built (see :func:`build_chars`). A Text stands in
    for a VBO handler on the object that owns it and keeps no position or angle of
    its own.

    Public attributes:

    * width: Width of the block of text, scaled by the font size.
    * height: Height of the block of text, scaled by the font size.
    * local_aabb: ``(2, 3)`` bounding box in the Text's unrotated frame.
    * local_obb: ``(8, 3)`` box corners made from ``local_aabb``.
    """

    _font_metrics_cache: dict[int, _FontMetrics] = {}

    @_check_types.do
    def __init__(self, text: str, size: float,
                 style: _ocp_ops.FontStyle | int,
                 h_align: _ocp_ops.TextAlign | int = _ocp_ops.TextAlign.LEFT,
                 local_tilt: _angle.Angle | None = None,
                 center_anchor: bool = False,
                 measure_only: bool = False):
        """
        Lay out a string, which may hold several lines separated by newlines.

        :param text: The string to lay out.
        :type text: str

        :param size: Font size; scales the glyph meshes, whose basis is 1.0.
        :type size: float

        :param style: Font style, as the enum or its value.
        :type style: :class:`~harness_designer.ocp_ops.FontStyle` or int

        :param h_align: How each line is positioned relative to the others when the
                        text has more than one line (a single line renders identically
                        regardless -- there is nothing for it to align against).
                        ``LEFT`` (the default) leaves every line's left edge flush
                        against local x=0. ``RIGHT`` and ``CENTER`` shift each line so
                        its right edge or midpoint lines up with the widest line's.
                        This is purely per-line justification -- see ``center_anchor``
                        for where local (0, 0, 0) itself sits.
        :type h_align: :class:`~harness_designer.ocp_ops.TextAlign` or int

        :param local_tilt: A fixed rotation applied to this Text's local geometry
                           (the bounds, see :meth:`_compute_local_bounds`, and every
                           render, see :meth:`render`), composed with whatever angle it
                           is rendered with and never stored anywhere else. It is for a
                           view that needs a Text tilted a fixed amount relative to the
                           owner's persisted angle (e.g. a top-down 2D view) without
                           that tilt becoming part of the persisted angle.
        :type local_tilt: :class:`~harness_designer.geometry.angle.Angle` or None

        :param center_anchor: ``False`` (default) leaves local (0, 0, 0) at the
                              bottom-left-of-widest-line baseline corner, which is what
                              the schematic's ``Cavity``, ``Housing`` and ``Terminal``
                              expect since they compute their own corner or
                              edge-relative offset against it. ``True`` shifts every
                              word by half the block's width and height, so local
                              (0, 0, 0) -- and so the world position a caller renders
                              or drags the Text at -- is the centre of the whole block
                              however many lines it has, matching the anchor a mouse
                              expects when placing or moving a ``Note``. It is
                              independent of ``h_align``, which only redistributes a
                              shorter line relative to the widest one.
        :type center_anchor: bool

        :param measure_only: ``True`` lays the string out from the glyph VBOs that
                             already exist and does NOT make its word VBOs, so it needs
                             no GL context -- for whatever only wants the width, height
                             or bounds (the database layer's cavity layout, say).
                             Everything about the geometry is the same. The word VBOs
                             are made the first time the Text is rendered (see
                             :meth:`render`), or by :meth:`build_vbos`, either of which
                             needs the context current.
        :type measure_only: bool

        :raises KeyError: A character's glyph has not been built.
        """

        if not isinstance(style, int):
            style = style.value

        if not isinstance(h_align, int):
            h_align = h_align.value

        self._size = size
        self._style = style
        self._local_tilt = local_tilt

        # Per WORD: its own shared VBO (the glyph's own, for a one-character
        # word -- see _word_vbo), and its own LOCAL (unrotated, font_size=1.0
        # basis) offset -- x is this line's own alignment offset (see line_x0
        # below) plus the cursor position of the word's first character, y is 0
        # for the last line and steps up by one line_height per line above it
        # (y, not z -- a glyph's own raw mesh has height on Y now, see
        # _tessellate_char's own docstring for why). Neither the per-character
        # cursor nor a glyph's own local x/y needs any further offset of its own,
        # because each cached glyph's own X/Y is left at the font's
        # own LEFT/BOTTOM-alignment reference (a real font-metric left
        # side-bearing/baseline, shared by every character in the font)
        # rather than centered on that glyph's own bounding box or
        # centroid -- see shapes/glyph.py's own docstring for why a
        # per-glyph center is exactly what made characters read with
        # mismatched left edges/bottoms once placed at a shared
        # string-local X/Y. A glyph's own local x=0 already *is* its
        # left edge, so a line's own left-to-right cursor can be used
        # as each glyph's local_x as-is (LEFT alignment: line_x0 is
        # always 0, so this reduces to exactly that existing
        # single-line behavior).
        self._vbos = []
        self._locals = []

        # Every word in the string, as ``(word, glyphs, x, y)`` with *glyphs* the
        # ``(glyph vbo, x within the word)`` of each of its characters and
        # ``(x, y)`` where the word starts -- what ``_vbos``/``_locals`` are laid
        # out from (see _layout), in either of its two forms.
        self._words: list[tuple[str, list, float, float]] = []

        # Whether ``_vbos`` holds the word VBOs (True) or the bare glyph VBOs a
        # measure-only Text starts with (False).
        self._merged = False

        # How far center_anchor moved every word.
        self._shift = (0.0, 0.0)

        # Per-glyph world position cache -- see render()'s own docstring
        # for why. ``None`` as the key means "never rendered yet" (always a miss).
        self._cached_key: tuple[bytes, bytes, bytes, bytes] | None = None
        self._cached_angle: _angle.Angle | None = None
        self._cached_glyph_scale: _point.Point | None = None
        self._cached_world_positions: list = []

        lines = text.split('\n')
        line_count = len(lines)
        line_height = CHARACTER_HEIGHT * _LINE_HEIGHT_SCALE

        # First pass: every line's own width, via the exact same real,
        # kerning-aware advance() the second pass below lays characters
        # out with -- needed up front because RIGHT/CENTER alignment
        # shifts a line relative to the *widest* one, which isn't known
        # until every line has been measured.
        line_widths = []
        for line in lines:
            cursor = 0.0
            last = len(line) - 1

            for i, char in enumerate(line):
                next_char = line[i + 1] if i != last else ''
                cursor += self._advance(char, next_char)

            line_widths.append(cursor)

        max_line_width = max(line_widths, default=0.0)
        height = 0.0

        for line_idx, line in enumerate(lines):
            # Line 0 (the top) gets the largest Y offset, the last line
            # gets 0 -- same top-to-bottom stacking convention
            # objects_schematic/housing.py's own corner label used
            # (built as separate single-line Text instances, back when
            # this class had no '\n'/multi-line support of its own).
            line_y = (line_count - 1 - line_idx) * line_height

            if h_align == _ocp_ops.TextAlign.CENTER.value:
                line_x0 = (max_line_width - line_widths[line_idx]) / 2.0
            elif h_align == _ocp_ops.TextAlign.RIGHT.value:
                line_x0 = max_line_width - line_widths[line_idx]
            else:
                line_x0 = 0.0

            cursor = 0.0
            last = len(line) - 1

            # The glyphs of the word being read -- ``(char, glyph vbo, x within
            # the word)`` -- and where the word starts on this line.
            word: list[tuple[str, _vbo_handler.PooledVBOHandler, float]] = []
            word_x0 = 0.0

            for i, char in enumerate(line):
                vbo, dims = self._get(char)

                if vbo is None:
                    # A space (no ink) ends the word.
                    self._add_word(word, line_x0 + word_x0, line_y)
                    word = []
                else:
                    if not word:
                        word_x0 = cursor

                    word.append((char, vbo, cursor - word_x0))
                    height = max(height, dims.y)

                next_char = line[i + 1] if i != last else ''
                cursor += self._advance(char, next_char)

            self._add_word(word, line_x0 + word_x0, line_y)

        # Total block height: from the last line's own baseline (Y=0)
        # up through every extra line stacked above it, plus the
        # tallest glyph's own span on top of that -- reduces to exactly
        # the single-line case (just `height`) when line_count == 1.
        total_height = (line_count - 1) * line_height + height

        self.width = max_line_width * size
        self.height = total_height * size

        if center_anchor:
            # Shift every word's own local position by half this
            # block's own (alignment-independent -- see __init__'s own
            # docstring) width/height, so local (0, 0, 0) becomes this
            # block's own center instead of its bottom-left-of-widest-
            # line baseline corner.
            self._shift = (max_line_width / 2.0, total_height / 2.0)

        self._layout(not measure_only)

        self._compute_local_bounds()

    @_check_types.do
    def _add_word(self, word: list, x: float, y: float) -> None:
        """
        Record a word and where it starts.

        :param word: ``(char, glyph vbo, x within the word)`` for each character.
                     Nothing is recorded when it is empty (a stretch of spaces).
        :type word: list

        :param x: Local X where the word starts.
        :type x: float

        :param y: Local Y of the word's line.
        :type y: float
        """

        if not word:
            return

        self._words.append((
            ''.join(char for char, _, _ in word),
            [(vbo, at) for _, vbo, at in word],
            x, y))

    @_check_types.do
    def _layout(self, merged: bool) -> None:
        """
        Set the VBO list and their local offsets from the recorded words.

        One VBO per word is used (its own cached one, see :meth:`_word_vbo`; a
        one-character word just uses its glyph's), or, when not merged, one per glyph,
        which makes nothing and so needs no GL context. Either way every glyph ends up
        in the same place, so the geometry and bounds are identical. The cached render
        positions are dropped.

        :param merged: Whether to use word VBOs instead of bare glyph VBOs.
        :type merged: bool
        """

        shift_x, shift_y = self._shift

        self._vbos = []
        self._locals = []

        for word, glyphs, x, y in self._words:
            x -= shift_x
            y -= shift_y

            if not merged:
                for vbo, at in glyphs:
                    self._vbos.append(vbo)
                    self._locals.append(_point.Point(x + at, y, 0.0))

                continue

            if len(glyphs) == 1:
                # One character: its own glyph VBO already IS the word.
                vbo = glyphs[0][0]
            else:
                vbo = self._word_vbo(word, glyphs)

            self._vbos.append(vbo)
            self._locals.append(_point.Point(x, y, 0.0))

        self._merged = merged

        # what render() cached was for the old list
        self._cached_key = None
        self._cached_world_positions = []

    @_check_types.do
    def build_vbos(self) -> None:
        """
        Make the word VBOs a measure-only Text left out, so it can be drawn.

        The GL context must be current. Does nothing if they already exist.
        """

        if not self._merged:
            self._layout(True)

    @_check_types.do
    def _word_vbo(self, word: str, glyphs: list) -> _vbo_handler.PooledVBOHandler:
        """
        The VBO of a word, reusing one already made for it.

        Otherwise a new one is made whose mesh is the word's glyphs merged into one, in
        the font_size=1.0 basis every glyph mesh is in (so it is drawn with exactly the
        transform a glyph would be). The VBO cache holds words weakly
        (``VBO_TYPE_MODEL``): this Text keeps its words alive, and a word nothing uses
        any more is freed.

        :param word: The word.
        :type word: str

        :param glyphs: ``(glyph vbo, x within the word)`` for each character.
        :type glyphs: list

        :returns: The word's VBO.
        :rtype: :class:`~harness_designer.gl.vbo.PooledVBOHandler`
        """

        id_ = _word_id(word, self._style)

        vbo = _vbo_handler.PooledVBOHandler.get(id_)
        if vbo is not None:
            return vbo

        verts = []
        smooth = []
        face = []
        count = 0

        for glyph, at in glyphs:
            verts.append(glyph.vertices.reshape(-1, 3) + np.array([at, 0.0, 0.0], dtype=np.float32))
            smooth.append(glyph.smooth_normals.reshape(-1, 3))
            face.append(glyph.face_normals.reshape(-1, 3))
            count += glyph.vertex_count

        verts = np.concatenate(verts)

        packed = np.concatenate((
            verts.ravel(), np.concatenate(smooth).ravel(), np.concatenate(face).ravel()
        )).astype(np.float32)

        aabb1, aabb2 = _utils.compute_aabb(verts)
        aabb = np.array([aabb1.as_float, aabb2.as_float], dtype=np.float32)
        obb = _utils.compute_obb(aabb1, aabb2)

        return _vbo_handler.PooledVBOHandler(
            id_, packed, count, aabb=aabb, obb=obb, arena_kind=_vbo_handler.VBO_TYPE_MODEL)

    @_check_types.do
    def _compute_local_bounds(self) -> None:
        """
        Set ``local_aabb`` and ``local_obb`` in the Text's own unrotated frame.

        The AABB is ``utils.compute_aabb`` of the Text's own mesh (``vertices``: every
        word placed, scaled by the font size, centre-anchored and tilted -- the same
        geometry :meth:`render` draws), so it is exactly the min and max of that mesh.
        The OBB is then made FROM the AABB (``utils.compute_obb``), never the other way
        around. Both are zero for a Text with no glyphs.

        Computed once here rather than lazily -- this Text's glyph layout never changes
        without a whole new Text being constructed (see e.g.
        ``objects_3d.note.Note._rebuild``), so nothing would ever make a cached result
        stale.

        This deliberately has nothing to do with ``h_align`` -- alignment is per-line
        justification, not a change in the overall block's size.
        """

        if not self._vbos:
            self.local_aabb = np.zeros((2, 3), dtype=np.float32)
            self.local_obb = np.zeros((8, 3), dtype=np.float32)
            return

        p1, p2 = _utils.compute_aabb(self.vertices.reshape(-1, 3))

        self.local_aabb = np.array([p1.as_float, p2.as_float], dtype=np.float32)
        self.local_obb = _utils.compute_obb(p1, p2)

    @_check_types.do
    def _advance(self, char: str, next_char: str) -> float:
        """
        How far the cursor moves after a character, kerning included.

        :param char: The character.
        :type char: str

        :param next_char: The character after it, or ``''`` at the end of a line.
        :type next_char: str

        :returns: Advance in the font_size=1.0 basis. A space, or a character with no
                  font metric, advances :data:`SPACE_ADVANCE`.
        :rtype: float
        """

        if char == ' ':
            return SPACE_ADVANCE

        advance_widths, kern = _FONT_METRICS[self._style]
        base = advance_widths.get(char, SPACE_ADVANCE)

        return base + kern.get((char, next_char), 0.0)

    @_check_types.do
    def _entry(self, char: str) -> tuple[_Union["_vbo_handler.VBOHandlerBase", None], "_point.Point", float]:
        """
        The cached glyph entry of a character in this Text's style.

        :param char: The character.
        :type char: str

        :returns: ``(vbo, dims, center_y)``.
        :rtype: tuple[:class:`~harness_designer.gl.vbo.VBOHandlerBase` or None,
                :class:`~harness_designer.geometry.point.Point`, float]

        :raises KeyError: The glyph has not been built.
        """

        entry = _CHARS.get(char)

        if entry is None or entry[self._style] is None:
            raise KeyError(
                f'glyph for {char!r} (style {self._style}) not built -- call build_chars() first'
                )

        return entry[self._style]

    @_check_types.do
    def center_y(self, char: str) -> float:
        """
        A character's vertical centre as an offset from the baseline.

        The value is in the font_size=1.0 basis -- distinct from the glyph's height,
        which says nothing about how much of it sits above or below the baseline.
        Currently unused -- no caller needs a glyph's mid-height offset yet.

        :param char: The character.
        :type char: str

        :returns: The offset.
        :rtype: float

        :raises KeyError: The glyph has not been built.
        """

        _vbo, _dims, cy = self._entry(char)
        return cy

    @_check_types.do
    def _get(self, char: str) -> tuple[_Union["_vbo_handler.VBOHandlerBase", None], _point.Point]:
        """
        The VBO and dimensions of a character's glyph.

        :param char: The character.
        :type char: str

        :returns: ``(vbo, dims)``; ``vbo`` is ``None`` for a space or newline.
        :rtype: tuple[:class:`~harness_designer.gl.vbo.VBOHandlerBase` or None,
                :class:`~harness_designer.geometry.point.Point`]

        :raises KeyError: The glyph has not been built.
        """

        vbo, dims, _center_y = self._entry(char)
        return vbo, dims

    @_check_types.do
    def word_draw_data(self) -> tuple[list[_vbo_handler.PooledVBOHandler], np.ndarray]:
        """
        The word VBOs and offsets, for a caller that draws the Text itself.

        Such a caller draws with
        :meth:`~harness_designer.gl.vbo.VBOHandlerBase.render_raw`. Each word's offset
        is from the Text's anchor in the Text's own (unrotated) frame, already scaled
        by the font size (``local * size``, z unscaled, exactly the ``local_pos``
        :meth:`render` rotates by the angle). A word is drawn at
        ``anchor + rotate(angle, offset)`` with the scale ``(size, size, 1)``, which is
        what :meth:`render` does for it, minus the ``Point`` / ``Angle`` objects and
        the cache that go with it. The protractor labels use it so a whole ring's
        labels are placed by array math
        (``rotation_handlers/rotation_ring/_protractor_base.py``). The word VBOs are
        made first if they do not exist yet.

        :returns: The word VBOs and, in the same order, a ``(words, 3)`` float64 array
                  of offsets.
        :rtype: tuple[list[:class:`~harness_designer.gl.vbo.PooledVBOHandler`],
                :class:`numpy.ndarray`]
        """

        if not self._merged:
            self.build_vbos()

        offsets = np.array([[float(local.x) * self._size, float(local.y) * self._size, float(local.z)]
                            for local in self._locals], dtype=np.float64).reshape(-1, 3)

        return list(self._vbos), offsets

    @_check_types.do
    def render(self, program: _Union["_shader_program.FacesProgram", "_shader_program.EdgesProgram", "_shader_program.VerticesProgram", "_shader_program.InkProgram"],
               position: _point.Point, angle: _angle.Angle, scale: _point.Point,
               smooth: bool | None) -> None:
        """
        Draw every word of the string with the owner's current transform.

        Each word's VBO (a glyph's, for a one-character word) gets its own world
        position computed from ``position``, ``angle`` and ``scale`` and is drawn by
        its own ``render()`` (see ``VBOHandlerBase.render`` in ``gl/vbo.py``), which
        sets its own uniforms. A Text never sets a GL uniform directly, or keeps any
        position or angle of its own between calls -- there is nothing to keep in sync,
        since every call is given the truth fresh.

        ``local_tilt`` (see :meth:`__init__`), if given, is composed with ``angle``
        here rather than baked into a stored angle, so it can never leak into
        whatever persisted angle the caller's came from.

        The world position of every word is expensive to re-derive (a ``Point``
        addition and rotation each, times however many labels are in the scene), and
        so is composing the tilt, for something that is constant almost every frame.
        Both are cached, keyed on the raw bytes of position, angle and scale (not
        identity -- the position is typically the same live, mutable ``Point`` object
        call after call, so an identity check would never see it change). They are
        recomputed only on the first call, or the first call after one of those
        values changes. The angle's Euler values are part of the key because adding
        two angles adds their Euler values.

        No axis is mirrored here -- every glyph's local X/Y/Z maps straight into this
        Text's local frame. A view that needs a different reading direction or
        orientation gets there through ``local_tilt``, never through an axis flip.

        :param program: Shader program to draw with; forwarded to each VBO.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram` or
                       :class:`~harness_designer.gl.shaders.program.EdgesProgram` or
                       :class:`~harness_designer.gl.shaders.program.VerticesProgram`

        :param position: World position of the owner.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: Rotation of the owner.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :param scale: Scale of the owner.
        :type scale: :class:`~harness_designer.geometry.point.Point`

        :param smooth: Smooth shading flag, forwarded to each VBO.
        :type smooth: bool or None
        """

        if not self._merged:
            # A measure-only Text: drawing is when its word VBOs are made (the
            # context is current here).
            self.build_vbos()

        euler = angle.as_euler_numpy
        if euler is None:
            euler_bytes = b''
        else:
            euler_bytes = euler.tobytes()

        # compared as raw bytes: this runs for every label on every frame
        key = (position.as_numpy.tobytes(), angle.as_quat_numpy.tobytes(),
               euler_bytes, scale.as_numpy.tobytes())

        if key != self._cached_key:
            self._cached_key = key

            if self._local_tilt is None:
                self._cached_angle = angle.copy()
            else:
                self._cached_angle = self._local_tilt + angle

            self._cached_glyph_scale = _point.Point(
                self._size * scale.x, self._size * scale.y, scale.z)

            world_positions = []
            for local in self._locals:
                local_pos = _point.Point(
                    local.x * self._size, local.y * self._size, local.z)
                world_positions.append(position + (local_pos @ self._cached_angle))

            self._cached_world_positions = world_positions

        angle = self._cached_angle
        glyph_scale = self._cached_glyph_scale

        for vbo, world_pos in zip(self._vbos, self._cached_world_positions):
            vbo.render(program, world_pos, angle, glyph_scale, smooth)

    # ------------------------------------------------------------------
    # VBOHandlerBase-compatible interface -- lets a Text stand in
    # directly as a BaseVar._vbo (e.g. objects_3d/objects_schematic/
    # objects_pegboard's own Note) so the generic render()/
    # is_dirty-check/_compute_obb()/_compute_aabb() pipeline in
    # objects/objectsvar/base_var.py never needs a Text-specific
    # branch or override of its own -- ``local_aabb``/``local_obb`` are
    # real, computed once by :meth:`_compute_local_bounds` (called at
    # the end of __init__, see its own docstring), not placeholders.
    # ------------------------------------------------------------------

    # None -- not camera-tracking -- until enable_camera_tracking() sets
    # a real, live-updated value (see that method and render_angle
    # below).
    _tracking_angle: _angle.Angle | None = None

    @property
    @_check_types.do
    def is_dirty(self) -> bool:
        """
        Always ``False``; part of the VBO handler interface.

        :returns: ``False``.
        :rtype: bool
        """

        return False

    @_check_types.do
    def render_angle(self, angle: _angle.Angle) -> _angle.Angle:
        """
        The angle the Text is to be drawn with.

        This is the owner's stored angle unchanged, or the Text's live camera-facing
        angle while tracking is enabled (see :meth:`enable_camera_tracking`).
        ``VBOHandlerBase.render_angle`` in ``gl/vbo.py`` is the passthrough sibling
        every ordinary mesh VBO has, with the calling contract all handler types share.

        :param angle: The owner's own stored angle.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`

        :returns: The angle to draw with.
        :rtype: :class:`~harness_designer.geometry.angle.Angle`
        """

        if self._tracking_angle is not None:
            return self._tracking_angle

        return angle

    @_check_types.do
    def enable_camera_tracking(self, owner: "CameraTrackedOwner", track_bounds: bool = True) -> None:
        """
        Start facing the 3D camera instead of the owner's stored angle.

        The owner only strictly needs a real ``.position`` -- e.g. a rotation rings
        protractor label, which has no OBB/AABB or canvas entry, tracks with
        ``track_bounds`` False and just gets :meth:`render_angle` kept live. The
        default is for a full ``objectsvar.base_var.BaseVar`` (e.g.
        ``objects_3d.note.Note``): it is registered with
        :class:`_CameraTrackingArena`, its ``_obb``/``_aabb`` are reassigned to views
        into the arena's buffers, and its ``refresh_canvas_registration()`` is called
        right after so the canvas's culling data doesn't silently go stale (see that
        class's docstring). Either way the Text is never told about drags or scale
        changes -- see the comment in ``objectsvar.base_var.BaseVar._update_position``
        for why a plain position change needs nothing from here.

        A no-op if tracking is already enabled.

        :param owner: Object this Text belongs to.
        :type owner: :class:`CameraTrackedOwner`

        :param track_bounds: Whether the owner's OBB/AABB are tracked too.
        :type track_bounds: bool
        """

        if self._tracking_angle is not None:
            return

        if track_bounds:
            result = _tracking_arena.register(owner, self.local_obb, self.local_aabb)
            owner._obb, owner._aabb = result  # NOQA

            owner.refresh_canvas_registration()
        else:
            _tracking_arena.register(owner)

        # A real (identity) Angle, not None, from the moment tracking
        # starts -- render_angle() must never see None here (that would
        # fall through this class's own "not tracking" contract) even
        # for the brief window before the very first real update() ever
        # runs.
        self._tracking_angle = _angle.Angle()

    @_check_types.do
    def disable_camera_tracking(self, owner: "CameraTrackedOwner") -> None:
        """
        Stop facing the camera.

        If the owner was tracking real OBB/AABB (see
        :meth:`enable_camera_tracking`), it is still sitting on views into the
        :class:`_CameraTrackingArena` buffers, about to be handed to some other
        registration -- so it needs genuinely independent arrays again, not an in-place
        write into memory it is about to stop owning. ``_obb`` is reset to ``None``
        (the "nothing computed yet" sentinel -- see
        ``objectsvar.base_var.BaseVar.__init__``) and ``_aabb`` to a fresh zeroed
        array, so ``_compute_obb`` and ``_compute_aabb`` fill detached arrays, and
        ``refresh_canvas_registration()`` then captures those for the canvas's culling.
        An owner that was never tracking bounds skips all of this.

        Callers that mean to keep the camera-facing angle the Text was just showing as
        the owner's new persisted angle must copy ``_tracking_angle`` into it
        themselves, BEFORE calling this -- see ``objects_3d.note.Note.lock_angle``.

        A no-op if tracking isn't currently enabled.

        :param owner: Object that was passed to :meth:`enable_camera_tracking`.
        :type owner: :class:`CameraTrackedOwner`
        """

        if self._tracking_angle is None:
            return

        had_bounds = _tracking_arena.unregister(owner)
        self._tracking_angle = None

        if not had_bounds:
            return

        owner._obb = None  # NOQA
        owner._aabb = np.ascontiguousarray(np.zeros((2, 3), dtype=np.float32))  # NOQA

        owner._compute_obb()  # NOQA
        owner._compute_aabb()  # NOQA

        owner.refresh_canvas_registration()

    # The whole string as ONE mesh, packed like every VBO's data (vertices,
    # then smooth normals, then face normals) and in this Text's own local frame
    # -- every word placed, scaled by the font size, centre-anchored and tilted
    # -- i.e. what would be drawn at position 0, angle 0, scale 1. It is only
    # for whatever needs the geometry (a mesh hit test, say): it is never
    # uploaded, the word VBOs are what get drawn. Built the first time it is
    # asked for -- most labels never are.
    _mesh: tuple[np.ndarray, int] | None = None

    @_check_types.do
    def _build_mesh(self) -> tuple[np.ndarray, int]:
        """
        The whole string as one mesh, built on first use and then cached.

        :returns: ``(packed, vertex_count)`` with the positions, smooth normals and
                  face normals in the Text's local frame.
        :rtype: tuple[:class:`numpy.ndarray`, int]
        """

        if self._mesh is not None:
            return self._mesh

        verts = []
        smooth = []
        face = []
        count = 0

        for vbo, local in zip(self._vbos, self._locals):
            v = vbo.vertices.reshape(-1, 3)

            verts.append(np.column_stack((
                (v[:, 0] + local.x) * self._size,
                (v[:, 1] + local.y) * self._size,
                v[:, 2] + local.z)).astype(np.float32))

            smooth.append(vbo.smooth_normals.reshape(-1, 3))
            face.append(vbo.face_normals.reshape(-1, 3))
            count += vbo.vertex_count

        if not count:
            self._mesh = (np.zeros((0,), dtype=np.float32), 0)
            return self._mesh

        verts = np.concatenate(verts)
        smooth = np.concatenate(smooth)
        face = np.concatenate(face)

        if self._local_tilt is not None:
            verts @= self._local_tilt
            smooth = smooth @ self._local_tilt
            face = face @ self._local_tilt

        packed = np.concatenate((verts.ravel(), smooth.ravel(), face.ravel())).astype(np.float32)

        self._mesh = (packed, count)
        return self._mesh

    @property
    @_check_types.do
    def data(self) -> np.ndarray:
        """
        The packed mesh data of the whole string.

        :returns: Vertices, then smooth normals, then face normals.
        :rtype: :class:`numpy.ndarray`
        """

        return self._build_mesh()[0]

    @property
    @_check_types.do
    def vertices(self) -> np.ndarray:
        """
        The vertex positions of the whole string's mesh.

        :returns: Flat array of positions.
        :rtype: :class:`numpy.ndarray`
        """

        packed, count = self._build_mesh()
        return packed[:count * 3]

    @property
    @_check_types.do
    def smooth_normals(self) -> np.ndarray:
        """
        The smooth normals of the whole string's mesh.

        :returns: Flat array of normals.
        :rtype: :class:`numpy.ndarray`
        """

        packed, count = self._build_mesh()
        return packed[count * 3:count * 6]

    @property
    @_check_types.do
    def face_normals(self) -> np.ndarray:
        """
        The face normals of the whole string's mesh.

        :returns: Flat array of normals.
        :rtype: :class:`numpy.ndarray`
        """

        packed, count = self._build_mesh()
        return packed[count * 6:]

    @property
    @_check_types.do
    def faces(self) -> None:
        """
        Always ``None``; the mesh has no index array.

        :returns: ``None``.
        :rtype: None
        """

        return None

    @property
    @_check_types.do
    def vertex_count(self) -> int:
        """
        The number of vertices in the whole string's mesh.

        :returns: Vertex count.
        :rtype: int
        """

        return self._build_mesh()[1]

    @staticmethod
    @_check_types.do
    def get_aspect() -> tuple[float, float, float]:
        """
        The aspect ratio expected by the VBO handler interface.

        :returns: Always ``(1.0, 1.0, 1.0)``.
        :rtype: tuple[float, float, float]
        """

        return 1.0, 1.0, 1.0

    @property
    @_check_types.do
    def ctx(self) -> "QtGui.QOpenGLContext":
        """
        The current OpenGL context.

        :returns: The context that is current.
        :rtype: :class:`~PySide6.QtGui.QOpenGLContext`

        :raises RuntimeError: No context is current.
        """

        from PySide6 import QtGui

        ctx = QtGui.QOpenGLContext.currentContext()
        if ctx is None:
            raise RuntimeError('context has not been acquired')

        return ctx

    @_check_types.do
    def acquire(self) -> None:
        """
        Do nothing; each word's cached VBO acquires its own GL resources lazily.
        """

    @_check_types.do
    def release(self) -> None:
        """
        Do nothing; a Text owns no VBO of its own to release.

        Its glyphs (see :func:`build_chars`) and words are globally shared and cached,
        and releasing them here would break every other Text using the same letters or
        words.
        """
