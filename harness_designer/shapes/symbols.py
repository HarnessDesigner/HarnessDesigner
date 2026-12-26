# © 2025-2026 Kevin G. Schlosser

"""
Schematic symbols: the SVG files, their triangles and the local cache of them.

The supplied symbols are the SVG and PNG files in ``image/electrical``, listed by
``symbols.json`` (a name and the connection points of each; see
``SCHEMATIC_SYMBOL_DESIGN.md``). On start-up their triangles are built into one
``<appdata>/electrical_symbols.hdm``, stamped with the application version and
rebuilt when the version differs. A user's own symbol has an ``.hdm`` of its own
in ``Config.symbols.user_path``.

Vertices are ``float32`` ``(x, y)`` pairs in the units of the SVG's view box
(100 x 60 for the supplied symbols, y down), measured from the centre of the view
box, three to a triangle, ready for ``GL_TRIANGLES``. Triangles may overlap.
"""

import os
import json
import math
import time
import xml.etree.ElementTree as _ElementTree
import numpy as np

from fontTools.pens.recordingPen import RecordingPen as _RecordingPen
from fontTools.svgLib.path import parse_path as _parse_path

from .. import utils as _utils
from .. import logger as _logger
from .. import config as _config
from .. import __version__ as _version
from .. import check_types as _check_types


SYMBOL_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'image', 'electrical')

_CACHE_NAME = 'electrical_symbols'

# A user's symbol is scaled to fit this box, the view box of the supplied symbols.
USER_SIZE = (100.0, 60.0)

# Largest turn covered by one triangle of a corner or a round end.
_ARC_STEP = math.pi / 8.0

# {guid: (first vertex, vertex count)} and the vertices of the supplied symbols,
# read from the cache file on first use. Replaced as one object, never changed.
_supplied_cache: tuple[dict, np.ndarray] | None = None


@_check_types.do
def supplied() -> list[dict]:
    """
    The supplied symbols, in the order they are stored in the cache.

    :returns: One ``{'name': str, 'pins': [{'name', 'x', 'y'}, ...]}`` per symbol,
              read from ``symbols.json``.
    :rtype: list[dict]
    """

    with open(os.path.join(SYMBOL_DIR, 'symbols.json'), 'r', encoding='utf-8') as f:
        return json.load(f)['symbols']


@_check_types.do
def cache_path() -> str:
    """
    The path of the supplied symbols' cache file.

    :returns: ``<appdata>/electrical_symbols.hdm``.
    :rtype: str
    """

    return os.path.join(_utils.get_appdata(), f'{_CACHE_NAME}{_utils.HDM_EXTENSION}')


@_check_types.do
def user_file(guid: str, extension: str) -> str:
    """
    The path of one of a user symbol's files.

    :param guid: The symbol's GUID.
    :type guid: str

    :param extension: File extension with its dot, e.g. ``'.svg'``.
    :type extension: str

    :returns: ``<user symbol path>/<guid[:2]>/<guid><extension>``.
    :rtype: str
    """

    return os.path.join(_config.Config.symbols.user_path, guid[:2], f'{guid}{extension}')


@_check_types.do
def is_stale() -> bool:
    """
    Whether the cache file has to be built.

    :returns: ``True`` when there is no readable cache file, or it was written by a
              different version of the application.
    :rtype: bool
    """

    path = cache_path()

    if not os.path.exists(path):
        return True

    try:
        return str(_utils.load_hdm_arrays(path)['version'][0]) != _version.string
    except Exception as err:  # NOQA -- a damaged cache is rebuilt
        _logger.traceback(err, f'unable to read {path}')
        return True


@_check_types.do
def invalidate() -> None:
    """
    Remove the cache file, so the next start builds it (and syncs the database) again.
    """

    global _supplied_cache

    _supplied_cache = None
    path = cache_path()

    if os.path.exists(path):
        os.remove(path)


@_check_types.do
def build_cache() -> None:
    """
    Build the triangles of every supplied symbol and save them to the cache file.

    A symbol whose SVG cannot be read is logged and stored with no vertices, and the
    file is then stamped with no version, so the next start tries again.
    """

    global _supplied_cache

    start = time.perf_counter()
    names = []
    ranges = []
    meshes = [np.empty((0, 2), dtype=np.float32)]
    first = 0
    version = _version.string

    for symbol in supplied():
        name = symbol['name']

        try:
            mesh = build_mesh(os.path.join(SYMBOL_DIR, f'{name}.svg'))
        except Exception as err:  # NOQA -- one bad file must not stop the others
            _logger.traceback(err, f'unable to build the symbol "{name}"')
            mesh = np.empty((0, 2), dtype=np.float32)
            version = ''

        names.append(name)
        ranges.append((first, len(mesh)))
        meshes.append(mesh)
        first += len(mesh)

    _utils.save_hdm_arrays(cache_path(), {
        'version': np.array([version]),
        'names': np.array(names),
        'ranges': np.array(ranges, dtype=np.int64).reshape(-1, 2),
        'vertices': np.concatenate(meshes)
    })

    _supplied_cache = None

    _logger.info(f'schematic symbols: built {len(names)} symbols, {first} vertices '
                 f'in {time.perf_counter() - start:.3f}s')


@_check_types.do
def load(guid: str, is_user: bool) -> np.ndarray:
    """
    The vertices of one symbol.

    :param guid: The symbol's ``guid`` column: its name for a supplied symbol.
    :type guid: str

    :param is_user: ``True`` for a symbol the user added.
    :type is_user: bool

    :returns: ``(N, 2)`` ``float32`` array, three rows to a triangle.
    :rtype: :class:`numpy.ndarray`

    :raises KeyError: A supplied symbol is not in the cache.
    :raises OSError: A user symbol's file cannot be read.
    """

    global _supplied_cache

    if is_user:
        return _utils.load_hdm(user_file(guid, _utils.HDM_EXTENSION))

    cache = _supplied_cache

    if cache is None:
        data = _utils.load_hdm_arrays(cache_path())
        index = {str(name): (int(row[0]), int(row[1]))
                 for name, row in zip(data['names'], data['ranges'])}
        cache = (index, data['vertices'])
        _supplied_cache = cache

    first, count = cache[0][guid]
    return cache[1][first:first + count]


@_check_types.do
def mesh_at(guid: str, is_user: bool, stroke: float) -> np.ndarray:
    """
    The vertices of one symbol with its lines thicker or thinner than drawn.

    :param guid: The symbol's identifier.
    :type guid: str

    :param is_user: Whether the user added the symbol.
    :type is_user: bool

    :param stroke: What the width of every line is multiplied by.
    :type stroke: float

    :returns: As :func:`load` returns them.
    :rtype: :class:`numpy.ndarray`

    :raises OSError: The symbol's file cannot be read.
    """

    if stroke == 1.0:
        return load(guid, is_user)

    if is_user:
        return build_user_mesh(user_file(guid, '.svg'), stroke)[0]

    return build_mesh(os.path.join(SYMBOL_DIR, f'{guid}.svg'), stroke)


@_check_types.do
def build_mesh(svg_path: str, stroke: float = 1.0) -> np.ndarray:
    """
    Turn an SVG file into triangles.

    Only ``<path>`` elements (with ``<g>`` and ``<title>``) are understood, without
    transforms or dashes. Strokes have mitre-free rounded corners and round or butt
    ends; fills use the nonzero rule.

    :param svg_path: The SVG file.
    :type svg_path: str

    :param stroke: What the width of every line is multiplied by.
    :type stroke: float

    :returns: ``(N, 2)`` ``float32`` array, three rows to a triangle, measured from
              the centre of the view box.
    :rtype: :class:`numpy.ndarray`

    :raises ValueError: The file holds something that is not understood.
    """

    triangles = []
    root = _ElementTree.parse(svg_path).getroot()
    left, top, width, height = [float(value) for value in root.attrib['viewBox'].split()]
    _walk(root, {}, triangles, stroke)

    if not triangles:
        raise ValueError(f'{svg_path!r} draws nothing')

    mesh = np.array(triangles, dtype=np.float64)

    # every triangle wound the same way
    a = mesh[:, 1] - mesh[:, 0]
    b = mesh[:, 2] - mesh[:, 0]
    area = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    flip = area < 0.0
    mesh[flip, 1], mesh[flip, 2] = mesh[flip, 2].copy(), mesh[flip, 1].copy()

    mesh -= (left + width / 2.0, top + height / 2.0)

    return mesh[np.abs(area) > 1e-9].reshape(-1, 2).astype(np.float32)


@_check_types.do
def build_user_mesh(svg_path: str, stroke: float = 1.0) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """
    Turn a user's SVG file into triangles the size of a supplied symbol.

    The view box is scaled, keeping its proportions, to fit :data:`USER_SIZE`.

    :param svg_path: The SVG file.
    :type svg_path: str

    :param stroke: What the width of every line is multiplied by.
    :type stroke: float

    :returns: The vertices, as :func:`build_mesh` returns them, and the ends of
              the file's open lines in the same units.
    :rtype: tuple[:class:`numpy.ndarray`, list[tuple[float, float]]]

    :raises ValueError: The file holds something that is not understood.
    """

    mesh = build_mesh(svg_path, stroke)
    root = _ElementTree.parse(svg_path).getroot()
    left, top, width, height = [float(value) for value in root.attrib['viewBox'].split()]
    factor = min(USER_SIZE[0] / width, USER_SIZE[1] / height)

    ends = []

    for element in root.iter():
        if element.tag.split('}')[-1] != 'path':
            continue

        for points, closed in _flatten(element.attrib.get('d', '')):
            if closed:
                continue

            for x, y in (points[0], points[-1]):
                ends.append((float((x - left - width / 2.0) * factor),
                             float((y - top - height / 2.0) * factor)))

    return (mesh * factor).astype(np.float32), ends


@_check_types.do
def _walk(element: _ElementTree.Element, inherited: dict, triangles: list, stroke: float) -> None:
    """
    Add the triangles of an SVG element and its children.

    :param element: The element.
    :type element: :class:`xml.etree.ElementTree.Element`

    :param inherited: Attributes of the elements around it.
    :type inherited: dict

    :param triangles: List the triangles are added to.
    :type triangles: list

    :raises ValueError: The element is not understood.
    """

    attributes = {**inherited, **element.attrib}
    tag = element.tag.split('}')[-1]

    if 'transform' in element.attrib:
        raise ValueError('transforms are not supported')

    if attributes.get('stroke-dasharray', 'none') != 'none':
        raise ValueError('dashed lines are not supported')

    if tag in ('svg', 'g'):
        for child in element:
            _walk(child, attributes, triangles, stroke)

        return

    if tag == 'title':
        return

    if tag != 'path':
        raise ValueError(f'<{tag}> elements are not supported')

    subpaths = _flatten(attributes.get('d', ''))

    if attributes.get('fill', '#000') != 'none':
        _fill([points for points, _ in subpaths], triangles)

    if attributes.get('stroke', 'none') != 'none':
        half = float(attributes.get('stroke-width', 1.0)) / 2.0 * stroke
        is_round = attributes.get('stroke-linecap', 'butt') == 'round'

        for points, closed in subpaths:
            _stroke(points, closed, half, is_round, triangles)


@_check_types.do
def _flatten(path_data: str) -> list:
    """
    Turn a path's ``d`` attribute into polylines.

    :param path_data: The attribute.
    :type path_data: str

    :returns: ``[(points, closed), ...]``. A closed polyline does not repeat its
              first point.
    :rtype: list
    """

    pen = _RecordingPen()
    _parse_path(path_data, pen)

    result = []
    points = []

    for operator, operands in pen.value:
        if operator == 'moveTo':
            points = [operands[0]]
        elif operator == 'lineTo':
            points.append(operands[0])
        elif operator == 'curveTo':
            _bezier(points, operands[0], operands[1], operands[2])
        elif operator == 'qCurveTo':
            # quadratic segments, with the on-curve points between controls implied
            controls = operands[:-1]

            for i, control in enumerate(controls):
                if i == len(controls) - 1:
                    end = operands[-1]
                else:
                    end = ((control[0] + controls[i + 1][0]) / 2.0,
                           (control[1] + controls[i + 1][1]) / 2.0)

                start = points[-1]
                first = (start[0] + 2.0 / 3.0 * (control[0] - start[0]),
                         start[1] + 2.0 / 3.0 * (control[1] - start[1]))
                second = (end[0] + 2.0 / 3.0 * (control[0] - end[0]),
                          end[1] + 2.0 / 3.0 * (control[1] - end[1]))
                _bezier(points, first, second, end)
        elif operator in ('closePath', 'endPath'):
            points = [p for i, p in enumerate(points)
                      if i == 0 or math.dist(p, points[i - 1]) > 1e-6]
            closed = operator == 'closePath'

            if closed and len(points) > 1 and math.dist(points[0], points[-1]) <= 1e-4:
                points.pop()

            if len(points) > 1:
                result.append((points, closed))

            points = []

    return result


@_check_types.do
def _bezier(points: list, control1: tuple, control2: tuple, end: tuple) -> None:
    """
    Add a cubic curve, starting at the last point, to a polyline.

    :param points: The polyline.
    :type points: list

    :param control1: First control point.
    :type control1: tuple

    :param control2: Second control point.
    :type control2: tuple

    :param end: End point.
    :type end: tuple
    """

    start = points[-1]
    length = (math.dist(start, control1) + math.dist(control1, control2) +
              math.dist(control2, end))
    count = max(4, min(32, int(length * 1.2)))

    for i in range(1, count + 1):
        t = i / count
        u = 1.0 - t
        points.append(tuple(
            u * u * u * start[k] + 3.0 * u * u * t * control1[k] +
            3.0 * u * t * t * control2[k] + t * t * t * end[k] for k in (0, 1)))


@_check_types.do
def _fan(centre: tuple, radius: float, angle: float, sweep: float, triangles: list) -> None:
    """
    Add a slice of a disc.

    :param centre: Centre of the disc.
    :type centre: tuple

    :param radius: Radius.
    :type radius: float

    :param angle: Angle the slice starts at, in radians.
    :type angle: float

    :param sweep: Angle it covers, negative to go the other way.
    :type sweep: float

    :param triangles: List the triangles are added to.
    :type triangles: list
    """

    count = max(1, math.ceil(abs(sweep) / _ARC_STEP))
    rim = [(centre[0] + radius * math.cos(angle + sweep * i / count),
            centre[1] + radius * math.sin(angle + sweep * i / count))
           for i in range(count + 1)]

    for i in range(count):
        triangles.append((centre, rim[i], rim[i + 1]))


@_check_types.do
def _stroke(points: list, closed: bool, half: float, is_round: bool, triangles: list) -> None:
    """
    Add the triangles of a thick polyline: a rectangle per segment, a wedge on the
    outside of each corner and, for round caps, a half disc at each end.

    :param points: The polyline.
    :type points: list

    :param closed: Whether the last point joins the first.
    :type closed: bool

    :param half: Half the line width.
    :type half: float

    :param is_round: Whether open ends are round.
    :type is_round: bool

    :param triangles: List the triangles are added to.
    :type triangles: list
    """

    count = len(points)

    if closed:
        segments = [(points[i], points[(i + 1) % count]) for i in range(count)]
    else:
        segments = [(points[i], points[i + 1]) for i in range(count - 1)]

    headings = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in segments]

    for (a, b), heading in zip(segments, headings):
        nx = -math.sin(heading) * half
        ny = math.cos(heading) * half
        corners = ((a[0] + nx, a[1] + ny), (b[0] + nx, b[1] + ny),
                   (b[0] - nx, b[1] - ny), (a[0] - nx, a[1] - ny))
        triangles.append((corners[0], corners[1], corners[2]))
        triangles.append((corners[0], corners[2], corners[3]))

    if closed:
        joints = range(len(segments))
    else:
        joints = range(1, len(segments))

    for i in joints:
        turn = headings[i] - headings[i - 1]
        turn = math.atan2(math.sin(turn), math.cos(turn))

        if abs(turn) < 1e-3:
            continue

        if turn > 0.0:
            side = -math.pi / 2.0
        else:
            side = math.pi / 2.0

        _fan(segments[i][0], half, headings[i - 1] + side, turn, triangles)

    if not closed and is_round:
        _fan(points[0], half, headings[0] + math.pi / 2.0, math.pi, triangles)
        _fan(points[-1], half, headings[-1] - math.pi / 2.0, math.pi, triangles)


@_check_types.do
def _fill(contours: list, triangles: list) -> None:
    """
    Add the triangles of a filled shape, using the nonzero rule.

    The shape is cut into horizontal bands at every vertex, and each piece of a
    band that is inside becomes two triangles. Holes need nothing special.

    :param contours: The shape's outlines, each a list of points.
    :type contours: list

    :param triangles: List the triangles are added to.
    :type triangles: list
    """

    edges = [(a, b) for c in contours for a, b in zip(c, c[1:] + c[:1])
             if abs(a[1] - b[1]) > 1e-9]
    levels = sorted({round(p[1], 6) for c in contours for p in c})

    for top, bottom in zip(levels, levels[1:]):
        middle = (top + bottom) / 2.0
        crossings = []

        for a, b in edges:
            if not min(a[1], b[1]) < middle < max(a[1], b[1]):
                continue

            slope = (b[0] - a[0]) / (b[1] - a[1])

            if b[1] > a[1]:
                direction = 1
            else:
                direction = -1

            crossings.append((a[0] + slope * (middle - a[1]), a[0] + slope * (top - a[1]),
                              a[0] + slope * (bottom - a[1]), direction))

        winding = 0
        left = None

        for crossing in sorted(crossings):
            if winding == 0:
                left = crossing

            winding += crossing[3]

            if winding == 0:
                corners = ((left[1], top), (crossing[1], top),
                           (crossing[2], bottom), (left[2], bottom))
                triangles.append((corners[0], corners[1], corners[2]))
                triangles.append((corners[0], corners[2], corners[3]))


# words of the supplied symbols' names that are written in capitals
_ACRONYMS = frozenset((
    'ac', 'adc', 'and', 'ansi', 'dac', 'dc', 'dip', 'dpdt', 'dpst', 'iec', 'igbt', 'jfet', 'jk', 'led', 'mosfet',
    'n', 'nand', 'nc', 'nmos', 'no', 'nor', 'not', 'npn', 'or', 'p', 'pmos', 'pnp', 'scr', 'spdt', 'spst', 'sr',
    'xnor', 'xor'
))


@_check_types.do
def display_name(name: str) -> str:
    """
    A symbol's name as it is listed: title cased, with acronyms in capitals.

    A word the user already wrote with a capital in it is left as it is.

    :param name: Name of the symbol.
    :type name: str

    :returns: The name to show.
    :rtype: str
    """

    words = []

    for word in name.split():
        if word != word.lower():
            words.append(word)
        elif word in _ACRONYMS:
            words.append(word.upper())
        else:
            words.append(word[0].upper() + word[1:])

    return ' '.join(words)
