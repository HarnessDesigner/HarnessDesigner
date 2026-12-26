# © 2025-2026 Kevin G. Schlosser

"""
Shape helper modules used to build reusable geometry and 2D overlays.

This subpackage collects small generators and painter-backed helpers used by
other parts of :mod:`harness_designer`.
"""
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import time

from .. import check_types as _check_types


if TYPE_CHECKING:
    from .. import ui as _ui
    from .. import splash as _splash


_arrow_vbo = None
_box_vbo = None
_circle_vbo = None
_cylinder_vbo = None
_disc_ring_vbo = None
_helix_vbo = None
_cylinder_helix_vbo = None
_stripe_cylinder_helix_vbo = None
_rectangle_vbo = None
_sphere_vbo = None
_sleeve_vbo = None


@_check_types.do
def cache_primitives(mainframe: "_ui.MainFrame", splash: "_splash.Splash") -> None:
    """
    Build the shared primitive VBOs and the full text-glyph set at startup.

    Creates the helix, arrow, box, cylinder, service loop (body and stripe),
    sphere, solder sleeve and disc ring VBOs, then every text glyph, and logs how
    long each shape took. Called once, right after the mainframe first becomes
    visible, as a task on a task thread with a GL context (see
    ``ui/mainframe.py``'s ``_open_project``): it touches no widget but the splash,
    which hands its own updates to the main thread.

    :param mainframe: Mainframe whose 3D editor GL context is used.
    :type mainframe: :class:`~harness_designer.ui.mainframe.MainFrame`

    :param splash: Still-visible startup splash to post status text and a progress
                   bar to (the glyph count is known up front) while these load.
                   Left up to the caller to destroy afterward.
    :type splash: :class:`~harness_designer.splash.Splash`
    """

    from . import arrow
    from . import box
    from . import circle
    from . import cylinder
    from . import cylinder_helix
    from . import disc_ring
    from . import helix
    from . import rectangle
    from . import sphere
    from . import sleeve
    from . import symbols
    from . import text

    global _arrow_vbo
    global _box_vbo
    global _circle_vbo
    global _cylinder_vbo
    global _disc_ring_vbo
    global _helix_vbo
    global _cylinder_helix_vbo
    global _stripe_cylinder_helix_vbo
    global _rectangle_vbo
    global _sphere_vbo
    global _sleeve_vbo

    @_check_types.do
    def _on_glyph_progress(done: int, total: int) -> None:
        """
        Drive the splash progress bar while the text glyphs are built.

        The call with ``done == 0`` starts the bar, later calls advance it and the
        last one closes it.

        :param done: Number of glyphs built so far.
        :type done: int

        :param total: Number of glyphs to build.
        :type total: int
        """

        if done == 0:
            splash.start_progress('Loading text glyphs...', total)
        else:
            splash.set_progress(done, f'Loading text glyphs... ({done}/{total})')

            if done == total:
                splash.end_progress_bar()

    # Per-shape timing -- most primitives below are plain numpy (box,
    # cylinder, sphere, disc_ring) and already near-instant, but the
    # OCCT-based ones (helix, cylinder_helix's two VBOs,
    # arrow) measured anywhere from tens of ms to several seconds each
    # before shapes/mesh_cache.py started caching all but helix (whose
    # mesh grows with the project's longest wire, so has no single
    # fixed result to cache) to disk. Logged as one line per shape plus
    # a total, so a cache hit vs. a cold/first-run rebuild is directly
    # visible in the log.
    timings: list[tuple[str, float]] = []

    @_check_types.do
    def _timed(label: str, fn: Callable[..., Any]) -> Any:
        """
        Run a shape builder and record how long it took.

        :param label: Name the elapsed time is logged under.
        :type label: str

        :param fn: Builder taking no arguments.
        :type fn: Callable[..., Any]

        :returns: Whatever ``fn`` returned.
        :rtype: Any
        """

        t0 = time.perf_counter()
        result = fn()
        timings.append((label, time.perf_counter() - t0))
        return result

    with mainframe.editor3d.context:
        overall_start = time.perf_counter()

        splash.SetText('Loading helix shape...')
        _helix_vbo = _timed('helix', lambda: helix.create_vbo(1999))

        splash.SetText('Loading arrow shape...')
        _arrow_vbo = _timed('arrow', arrow.create_vbo)

        splash.SetText('Loading box shape...')
        _box_vbo = _timed('box', box.create_vbo)

        splash.SetText('Loading cylinder shape...')
        _cylinder_vbo = _timed('cylinder', cylinder.create_vbo)

        splash.SetText('Loading cylinder helix shape...')
        _cylinder_helix_vbo = _timed('cylinder_helix', cylinder_helix.create_vbo)

        splash.SetText('Loading cylinder helix stripe shape...')
        _stripe_cylinder_helix_vbo = _timed(
            'cylinder_helix_stripe', cylinder_helix.create_stripe_vbo)

        splash.SetText('Loading sphere shape...')
        _sphere_vbo = _timed('sphere', sphere.create_vbo)

        splash.SetText('Loading solder sleeve shape...')
        _sleeve_vbo = _timed('sleeve', sleeve.create_vbo)

        splash.SetText('Loading disc ring shape...')
        _disc_ring_vbo = _timed('disc_ring', disc_ring.create_vbo)

        text.build_chars(mainframe, _on_glyph_progress)

        # only the triangles are built here; a symbol's VBO is made when it is first used
        if symbols.is_stale():
            splash.SetText('Building schematic symbols...')

            try:
                symbols.build_cache()
            except Exception as err:  # NOQA -- start-up goes on without symbols
                mainframe.logger.traceback(err, 'unable to build the schematic symbols')

        # _rectangle_vbo = rectangle.create_vbo()
        # _circle_vbo = circle.create_vbo()

        overall_total = time.perf_counter() - overall_start
        breakdown = ', '.join(f'{label}={dt * 1000:.1f}ms' for label, dt in timings)
        mainframe.logger.info(
            f'primitive shapes: {overall_total:.3f}s total '
            f'(text glyphs timed separately, see above) -- {breakdown}')
