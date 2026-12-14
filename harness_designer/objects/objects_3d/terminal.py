# © 2025-2026 Kevin G. Schlosser

"""
The 3D view of a terminal, its placement methods and its context menu.
"""

from typing import TYPE_CHECKING, Union as _Union
from collections.abc import Callable

import os
from decimal import Decimal as _Decimal, ROUND_HALF_UP as _ROUND_HALF_UP

import numpy as np
from PySide6 import QtCore, QtWidgets

from ...ui.widgets import context_menus as _context_menus
from ...geometry import point as _point
from ...geometry import angle as _angle
from . import base_3d as _base_3d
from . import menu_ops as _menu_ops
from ...gl.canvas_base import interaction as _interaction
from ...shapes import cylinder as _cylinder
from ...shapes import box as _box
from ...gl import materials as _materials
from ... import color as _color
from ... import config as _config
from ... import check_types as _check_types
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from ...ui.editor_3d import editor_3d as _editor_3d
    from .. import ObjectBase as _ObjectBase
    from ...database.project_db import pjt_terminal as _pjt_terminal
    from ...database.project_db import pjt_cavity as _pjt_cavity_db
    from ...database.global_db import model3d as _model3d
    from ...database.global_db import terminal as _global_terminal
    from .. import terminal as _terminal
    from .. import wire as _wire
    from .. import housing as _housing
    from .. import cavity as _cavity
    from ...gl import shaders as _shaders
    from ... import ui as _ui
    from ...ui.dialogs import part_search as _part_search


Config = _config.Config.editor_3d

_BASE_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
_GENERIC_MODEL_PATH = os.path.join(_BASE_PATH, 'models')


def _generic_blade_size(blade_size: float) -> float:
    """
    Round a blade size to its first decimal place for a generic model name.

    The result is the size half of a ``generic terminal <gender> <size>[
    round].stp`` file name, for example ``2.79`` -> ``2.8``, ``0.64`` -> ``0.6``,
    ``1.57`` -> ``1.6`` and ``6.35`` -> ``6.4``.

    Catalog sizes that differ only in the second decimal (``0.63`` / ``0.635`` /
    ``0.64``, ``2.79`` / ``2.8``) look for the same generic file; a size lands
    where it rounds (user, 2026-11-19), so ``6.3`` and ``6.35`` are two files
    (``6.3`` and ``6.4``). Half rounds up, done in :class:`~decimal.Decimal` from
    the number's own text: ``round()`` would round half to even on a float that is
    not exactly the written value (``round(4.75, 1)`` -> ``4.8`` but
    ``round(6.35, 1)`` -> ``6.3``).

    :param blade_size: Catalog blade size in mm.
    :type blade_size: float

    :returns: The rounded size.
    :rtype: float
    """

    return float(_Decimal(str(blade_size)).quantize(_Decimal('0.1'), rounding=_ROUND_HALF_UP))


def _generic_gender(part: '_global_terminal.Terminal', pjt_cavity: '_pjt_cavity_db.PJTCavity | None') -> str | None:
    """
    Decide which gender of generic model a terminal part gets.

    That is the terminal's own gender when it has one. A terminal without one
    (catalog gender Unknown) takes the gender of the housing it sits in (user,
    2026-11-19: a female housing holds female terminals, a male housing male
    ones), the same order ``handlers.terminal_handler._resolve_is_male`` uses.
    There is no guess when the housing's gender is unknown too, or the terminal is
    not in a cavity yet.

    :param part: The catalog terminal.
    :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

    :param pjt_cavity: Project cavity the terminal sits in, or ``None``.
    :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity` | None

    :returns: ``'male'``, ``'female'``, or ``None`` when neither is known.
    :rtype: str | None
    """

    genders = [part.gender]

    if pjt_cavity is not None:
        pjt_housing = pjt_cavity.housing

        if pjt_housing is not None:
            genders.append(pjt_housing.part.gender)

    for gender in genders:
        name = ((gender.name if gender is not None else None) or '').strip().lower()

        if name in ('male', 'female'):
            return name

    return None


@capturable()
class Terminal(_base_3d.Base3D):
    """
    The 3D view of a terminal.

    The terminal is a box, or a cylinder for a round one, in its plating colour
    with a polished material, replaced by the part's 3D model once that loads. A
    terminal is either seated in a cavity or free (on a wire end or on its own).
    A seated terminal also marks its cavity's wire side and pin side faces on the
    housing mesh (see :meth:`render_cavity_overlay`).

    ``_floor_lock_exempt`` is set because the position of a seated terminal is
    always computed from its cavity and never placed freely by the user, so floor
    locking would silently overwrite the computed height and save that.
    """

    __dump_schema__ = (
        Attr('_part', severity=2),
        Attr('_overlay_cavity_id', severity=2),
        Attr('_overlay_cavity_obj', severity=2),
        Attr('_overlay_wire_surf_idx', severity=2),
        Attr('_overlay_pin_surf_idx', severity=2),
    )

    parent: "_terminal.Terminal" = None
    db_obj: "_pjt_terminal.PJTTerminal" = None

    # Position is always computed from the owning cavity (see
    # terminal_handler._female_terminal_position/_male_terminal_position),
    # never placed freely by the user -- floor lock would silently overwrite
    # that computed Y and persist the overwrite to the DB.
    _floor_lock_exempt = True

    @_check_types.do
    def __init__(self, parent: "_terminal.Terminal",
                 db_obj: "_pjt_terminal.PJTTerminal"):
        """
        Build the placeholder shape, pick a generic model if needed and load it.

        The placeholder is scaled by the part's effective size, falling back to the
        cavity's dimensions for any measurement the part is missing.

        A part with no model is given a generic one where there is a fit: the solid
        Deutsch male or female model for listed Deutsch part numbers, otherwise a
        ``generic terminal`` file matching the gender, blade size and shape.

        :param parent: The terminal wrapper object this view belongs to.
        :type parent: :class:`~harness_designer.objects.terminal.Terminal`

        :param db_obj: The terminal's project database row.
        :type db_obj: :class:`~harness_designer.database.project_db.pjt_terminal.PJTTerminal`
        """

        with parent.mainframe.editor3d.context:
            self._part = db_obj.part
            color = self._part.plating.color
            self._color = color.ui
            material = _materials.Polished(color.ui)

            model = self._part.model3d

            is_round = self._part.round_terminal

            if is_round:
                vbo = _cylinder.create_vbo()
            else:
                vbo = _box.create_vbo()

            # Placeholder/analog geometry shown while the real model downloads
            # (or when none is assigned) -- fall back to the cavity's own
            # dimensions when this part is missing any of its own measurements.
            pjt_cavity = db_obj.cavity
            if pjt_cavity is not None:
                width, height, length = self._part.effective_size(pjt_cavity.part)
            else:
                width, height, length = self._part.width, self._part.height, self._part.length

            if model is None:
                family = self._part.family.name.lower()
                series = self._part.series.name.lower()

                if family == 'deutsch' or series == 'deutsch':
                    pn = self._part.part_number

                    for pre in (
                        '2362989-1', '5960-203-04141', '0460-256',
                        '0460-002', '0460-010', '0460-202', '0460-204'
                    ):
                        if pn.startswith(pre):
                            filepath = os.path.join(_GENERIC_MODEL_PATH, 'deutsch terminal male solid.stl')
                            model = parent.mainframe.global_db.models3d_table.insert(filepath)

                            if model is not None:
                                self._part.model3d_id = model.db_id

                            break
                    else:
                        for pre in (
                            '0462-004', '0462-005', '0462-006',
                            '0462-201', '0462-203'
                        ):
                            if pn.startswith(pre):
                                filepath = os.path.join(_GENERIC_MODEL_PATH, 'deutsch terminal female solid.stl')
                                model = parent.mainframe.global_db.models3d_table.insert(filepath)

                                if model is not None:
                                    self._part.model3d_id = model.db_id
                else:
                    # a terminal with no gender of its own takes the gender of the housing it sits in
                    gender = _generic_gender(self._part, pjt_cavity)
                    blade_size = self._part.blade_size

                    if gender is not None and blade_size:
                        filename = f'generic terminal {gender} {_generic_blade_size(blade_size)}'

                        if is_round:
                            filename += ' round'

                        filename += '.stp'

                        filepath = os.path.join(_GENERIC_MODEL_PATH, filename)
                        if os.path.exists(filepath):
                            model = parent.mainframe.global_db.models3d_table.insert(filepath)

                            if model is not None:
                                self._part.model3d_id = model.db_id

            scale = _point.Point(width, height, length)
            angle = db_obj.angle3d

            super().__init__(parent, db_obj, vbo, angle, db_obj.position3d, scale, material)

            # Cavity surface overlay (wire-side always, pin-side for
            # female/undetermined-gender terminals) — resolved lazily in
            # render() and cached until the owning cavity changes.
            self._overlay_cavity_id = None
            self._overlay_housing_3d = None
            self._overlay_cavity_obj = None
            self._overlay_wire_surf_idx: int | None = None
            self._overlay_wire_marker = None
            self._overlay_pin_surf_idx: int | None = None

            # Set by set_snap_highlight() while an add-wire/drag session has
            # this terminal as a current snap target -- overrides the
            # wire-side surface color computed below (free-floating case:
            # the whole mesh instead, via identify()). Never affects the
            # pin-side overlay -- only the wire-side is ever a wire's own
            # attach point.
            self._snap_highlight_material: _materials.GLMaterial | None = None

        # model.load()'s callback (_set_model) always fires, whether the
        # model needed a fresh download/conversion or was already cached
        # from a prior session -- checked here, before load() can possibly
        # run synchronously, to tell those two cases apart once _set_model
        # actually fires. uuid is only populated once conversion finishes,
        # so uuid is None means this is a genuine first-time download: the
        # placeholder scale above was necessarily computed from Terminal.
        # effective_size/catalog dimensions (no model to measure yet), which
        # can meaningfully differ from the real, converted model's size, so
        # the position (computed from that same placeholder length by
        # AddTerminalHandler) needs recomputing once the real model lands.
        # uuid already set means the position was already computed from
        # real model data (or a user has since moved it) -- leave it alone.
        self._model_is_first_download = model is not None and model.uuid is None

        if model is not None:
            model.load(self._part.manufacturer.name,
                       self._part.part_number, self._set_model)

    @_check_types.do
    def _update_position(self, position: _point.Point) -> None:
        """
        Follow a moved position and carry a free terminal's wire points along.

        The wire points of a seated terminal are carried by its housing, so for one
        this adds nothing to the base update.

        :param position: The position point that changed.
        :type position: :class:`~harness_designer.geometry.point.Point`
        """

        super()._update_position(position)

        # A free-standing terminal's wire points ride along with it (no-op
        # for a seated one -- its housing carries them).
        self.db_obj.sync_free_wire_points('3d')

    @_check_types.do
    def _update_angle(self, angle: _angle.Angle) -> None:
        """
        Follow a changed angle and carry a free terminal's wire points along.

        :param angle: The angle that changed.
        :type angle: :class:`~harness_designer.geometry.angle.Angle`
        """

        super()._update_angle(angle)
        self.db_obj.sync_free_wire_points('3d')

    @property
    @_check_types.do
    def smooth(self) -> bool:
        """
        Whether the terminal is drawn with smooth shading.

        :returns: The row's own setting, or the editor's ``smooth_terminals`` default when
                  the row has none.
        :rtype: bool
        """

        smooth = self.db_obj.smooth
        if smooth is None:
            smooth = Config.renderer.smooth_terminals

        return smooth

    @smooth.setter
    @_check_types.do
    def smooth(self, value: bool | None) -> None:
        """
        Store the smoothing setting on the view and on the database row.

        :param value: ``True`` or ``False``, or ``None`` to follow the editor's
                      default.
        :type value: bool | None
        """

        self._smooth = value

        try:
            self.db_obj.smooth = value
        except AttributeError:
            pass

    @_check_types.do
    def _set_model(self, model: "_model3d.Model3D") -> None:
        """
        Take over a loaded model and correct what depended on the placeholder.

        Listed Deutsch part numbers are rescaled to the part's own size. When this is
        the first download of the model, the terminal is repositioned from the real
        model, and a seated terminal is given its cavity's angle again, so it is right
        whatever happened to it between being added and the model being ready.

        :param model: The loaded catalog 3D model.
        :type model: :class:`~harness_designer.database.global_db.model3d.Model3D`
        """

        super()._set_model(model)

        family = self._part.family.name.lower()
        series = self._part.series.name.lower()

        if family == 'deutsch' or series == 'deutsch':
            pn = self._part.part_number

            for pre in (
                '2362989-1', '5960-203-04141', '0460-256', '0460-002',
                '0460-010', '0460-202', '0460-204', '0462-004', '0462-005',
                '0462-006', '0462-201', '0462-203'
            ):
                if pn.startswith(pre):
                    width, height, length = self._part.size

                    if width and height and length:
                        with self._scale:
                            self._scale.x = width
                            self._scale.y = height
                            self._scale.z = length
                    break

        if self._model_is_first_download:
            self._model_is_first_download = False

            from ...handlers import terminal_handler as _terminal_handler
            from ...handlers import handler_base as _handler_base

            _terminal_handler.reposition_from_model(self.db_obj)

            # The model has just arrived (and been oriented by the user, the first time): a terminal seated in a cavity takes that
            # cavity's angle again here, so it is right whatever happened to it between being added and the model being ready (a
            # housing that is rotated stands the terminals in its cavities the same way).
            pjt_cavity = self.db_obj.cavity
            if pjt_cavity is not None:
                # set_angle_from_cavity takes the facade (it reads .obj3d and .db_obj), not this 3D view.
                _handler_base.HandlerBase.set_angle_from_cavity(self.parent, pjt_cavity)

    @_check_types.do
    def _refresh_overlay_state(self) -> None:
        """
        Work out which housing mesh surfaces this terminal overlays.

        The lookup of the cavity and housing objects (walking ``get_object()`` chains)
        is cached by cavity id, so it is cheap while the owning cavity doesn't change.
        The cavity's ``surf_idx``, ``wire_surf_idx`` and ``_wire_marker`` are read on
        every call, uncached: ``match_cavity_surfaces`` runs asynchronously (once the
        housing's model has loaded) and can still be pending the first few times the
        terminal is drawn (for example on project load, where every object is built
        before any housing's model callback has run), and caching a still unset value
        would freeze the overlay off for good.
        """

        pjt_cavity = self.db_obj.cavity
        cavity_id = pjt_cavity.db_id if pjt_cavity is not None else None

        if cavity_id != self._overlay_cavity_id:
            self._overlay_cavity_id = cavity_id
            self._overlay_housing_3d = None
            self._overlay_cavity_obj = None

            if pjt_cavity is not None:
                cavity_obj = pjt_cavity.get_object()
                if cavity_obj is not None and cavity_obj.obj3d is not None:
                    housing_pjt = pjt_cavity.housing
                    housing_obj = (
                        housing_pjt.get_object() if housing_pjt is not None else None)
                    if housing_obj is not None and housing_obj.obj3d is not None:
                        self._overlay_cavity_obj = cavity_obj
                        self._overlay_housing_3d = housing_obj.obj3d

        self._overlay_wire_surf_idx = None
        self._overlay_wire_marker = None
        self._overlay_pin_surf_idx = None

        if self._overlay_cavity_obj is None:
            return

        cavity_3d = self._overlay_cavity_obj.obj3d
        if cavity_3d.wire_surf_idx >= 0:
            self._overlay_wire_surf_idx = cavity_3d.wire_surf_idx
        elif cavity_3d._wire_marker is not None:  # NOQA
            self._overlay_wire_marker = cavity_3d._wire_marker  # NOQA

        if self._pin_overlay_needed(pjt_cavity) and cavity_3d.surf_idx >= 0:
            self._overlay_pin_surf_idx = cavity_3d.surf_idx

    @_check_types.do
    def _pin_overlay_needed(self, pjt_cavity: "_pjt_cavity_db.PJTCavity") -> bool:
        """
        Decide whether this terminal shows a pin side overlay.

        A male terminal never does and a female one always does. For an undetermined
        gender the housing's gender decides, and it is shown unless the housing is
        male.

        :param pjt_cavity: Project cavity the terminal sits in.
        :type pjt_cavity: :class:`~harness_designer.database.project_db.pjt_cavity.PJTCavity`

        :returns: ``True`` when the pin side overlay is drawn.
        :rtype: bool
        """

        term_gender = (self._part.gender.name or '').strip().lower()
        if term_gender == 'male':
            return False
        if term_gender == 'female':
            return True

        housing_gender = (pjt_cavity.housing.part.gender.name or '').strip().lower()
        if housing_gender == 'male':
            return False

        return True

    @_check_types.do
    def set_snap_highlight(self, material: _materials.GLMaterial | None) -> None:
        """
        Set or clear the snap feedback colour for an add-wire or drag session.

        A free terminal (no cavity) has its whole mesh visible, so this is the same as
        ``identify()``. A seated terminal never shows in this view (see
        ``Cavity.identify``), only its cavity's wire side overlay does, so the material
        is stored for :meth:`render_cavity_overlay` to read; the pin side overlay, which
        has nothing to do with where a wire attaches, is left alone.

        :param material: Highlight material, or ``None`` to go back to normal.
        :type material: :class:`~harness_designer.gl.materials.GLMaterial` | None
        """

        self._snap_highlight_material = material

        if self.db_obj.cavity is None:
            self.identify(material)

    @_check_types.do
    def render_cavity_overlay(self, shaders: "_shaders.ShaderProgram") -> None:
        """
        Draw the terminal's wire side and pin side overlays on its housing's mesh.

        Called from the housing view's ``render()`` right after the housing's own
        mesh, NOT from this terminal's ``render()``: the per frame draw order sorts
        opaque objects by camera distance, not by any housing and terminal relation.
        Drawn from the terminal's own render the overlay was just as likely to land
        before the housing's opaque mesh as after it, and since it is drawn with depth
        writes off the housing then painted over it, which made it visible only some
        of the time. (A selected, translucent housing is drawn after every opaque
        object, which is why its overlays always showed.)

        The colour is the selection colour while the cavity is selected, else the
        terminal's plating colour; the polished material's own diffuse colour is
        nearly the same for every terminal and can't tell them apart. A snap highlight
        overrides the wire side only.

        :param shaders: The canvas's shader programs.
        :type shaders: :class:`~harness_designer.gl.shaders.ShaderProgram`
        """

        self._refresh_overlay_state()

        housing_3d = self._overlay_housing_3d
        if housing_3d is None:
            return

        cavity_obj = self._overlay_cavity_obj
        if cavity_obj is not None and cavity_obj.is_selected:
            color = self._selected_material.diffuse
        else:
            # self._unselected_material is a PolishedMaterial -- it remaps
            # any input color into a narrow metallic-looking band (see
            # PolishedMaterial.__init__), so its .diffuse is nearly the same
            # dull gray/brass regardless of the terminal's actual color and
            # is useless as a distinct identifier. Use the terminal's raw
            # color instead, same as self._color already stores.
            color = self._color.rgba_scalar

        # The wire-side surface alone doubles as the snap-feedback target
        # for a cavity-seated terminal (see set_snap_highlight) -- the
        # terminal itself has no mesh of its own visible in this view, so
        # this surface is the only thing an add-wire/drag session has to
        # highlight. Never applies to the pin-side overlay below, which
        # has nothing to do with where a wire attaches.
        if self._snap_highlight_material is not None:
            wire_color = self._snap_highlight_material.diffuse
        else:
            wire_color = color

        if self._overlay_wire_surf_idx is not None:
            housing_3d.render_surface_overlay(shaders, self._overlay_wire_surf_idx, wire_color)
        elif self._overlay_wire_marker is not None:
            housing_3d.render_marker_overlay(shaders, self._overlay_wire_marker, wire_color)

        if self._overlay_pin_surf_idx is not None:
            housing_3d.render_surface_overlay(shaders, self._overlay_pin_surf_idx, color)

    @property
    @_check_types.do
    def seal_position(self) -> _point.Point:
        """
        The position a seal on this terminal goes to, which is the wire position.

        :returns: The row's 3D wire position point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.wire_position

    @property
    @_check_types.do
    def wire_position(self) -> _point.Point:
        """
        The point a wire attaches to.

        :returns: The row's 3D wire position point.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        return self.db_obj.wire_position3d

    @classmethod
    @_check_types.do
    def _search_params_for_cavity(
        cls, mainframe: "_ui.MainFrame", housing: "_housing.Housing", cavity: "_cavity.Cavity"
    ) -> "_part_search.SearchParameters":
        """
        Seed the part search for adding a terminal into one given cavity.

        The cavity's own curated ``compat_terminals`` list is used when the catalog
        has one, as real ``part number: "PN1", "PN2"`` search text, visible and further
        editable in the search box. Otherwise the housing's gender plus this cavity's
        expected blade sizes (or, without those, a largest size from its dimensions)
        are used, as if the user had typed those filters: a live filter against the
        current catalog each time the dialog opens, not a precomputed part number list
        that goes stale. This fixed a part silently dropping out of the default view
        after its own dimensions were filled in the first time it was used (see the
        "Compat-seed integration" notes in ``ui.dialogs.part_search``).

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param housing: Housing that owns the cavity.
        :type housing: :class:`~harness_designer.objects.housing.Housing`

        :param cavity: Cavity the terminal goes into.
        :type cavity: :class:`~harness_designer.objects.cavity.Cavity`

        :returns: The search parameters.
        :rtype: :class:`~harness_designer.ui.dialogs.part_search.SearchParameters`
        """

        from ...ui.dialogs import part_search as _part_search

        g_cavity = cavity.db_obj.part
        g_housing = housing.db_obj.part

        compat = g_cavity.compat_terminals
        if compat:
            params = _part_search.SearchParameters()
            for t in compat:
                params.add('part_number', _part_search.SearchTerm(phrase=t.part_number))
            return params

        params = _part_search.SearchParameters()

        gender = mainframe.global_db.genders_table[g_housing.gender_id]
        params.add('gender_id', _part_search.SearchTerm(phrase=gender.name))

        terminal_sizes = g_cavity.terminal_sizes
        if terminal_sizes:
            for size in terminal_sizes:
                params.add('blade_size', _part_search.SearchTerm(value=str(size)))
            return params

        max_dim = max(g_cavity.width or 0.0, g_cavity.height or 0.0)
        if max_dim > 0.0:
            params.add('blade_size', _part_search.SearchTerm(operator='<=', value=str(max_dim)))

        return params

    @classmethod
    @_check_types.do
    def _search_params_for_housing(
        cls, mainframe: "_ui.MainFrame", housing: "_housing.Housing"
    ) -> "_part_search.SearchParameters":
        """
        Seed the part search for adding terminals to a housing.

        The same rules as :meth:`_search_params_for_cavity`, taken across every cavity
        in the housing instead of just one.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param housing: Housing the terminals are added to.
        :type housing: :class:`~harness_designer.objects.housing.Housing`

        :returns: The search parameters.
        :rtype: :class:`~harness_designer.ui.dialogs.part_search.SearchParameters`
        """

        from ...ui.dialogs import part_search as _part_search

        g_housing = housing.db_obj.part

        compat = g_housing.compat_terminals
        if compat:
            params = _part_search.SearchParameters()
            for t in compat:
                params.add('part_number', _part_search.SearchTerm(phrase=t.part_number))
            return params

        params = _part_search.SearchParameters()

        gender = mainframe.global_db.genders_table[g_housing.gender_id]
        params.add('gender_id', _part_search.SearchTerm(phrase=gender.name))

        all_sizes = set()
        for g_cav in g_housing.cavities:
            all_sizes.update(g_cav.terminal_sizes)

        if all_sizes:
            for size in all_sizes:
                params.add('blade_size', _part_search.SearchTerm(value=str(size)))
            return params

        max_dim = 0.0
        for pjt_cav in housing.db_obj.cavities:
            g_cav = pjt_cav.part
            max_dim = max(max_dim, g_cav.width or 0.0, g_cav.height or 0.0)

        if max_dim > 0.0:
            params.add('blade_size', _part_search.SearchTerm(operator='<=', value=str(max_dim)))

        return params

    @staticmethod
    @_check_types.do
    def _pick_free_part(mainframe: "_ui.MainFrame") -> _Union["_global_terminal.Terminal", None]:
        """
        Choose the part for a terminal that does not go into a cavity.

        Opens the part search dialog (with no cavity derived filters) and then asks
        for any missing dimensions.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :returns: The catalog terminal, or ``None`` when a dialog was cancelled.
        :rtype: :class:`~harness_designer.database.global_db.terminal.Terminal` | None
        """

        from ...handlers import terminal_handler as _terminal_handler
        from ...ui.dialogs import part_search as _part_search
        from ...ui import editor_db as _editor_db
        from ...ui.dialogs.dimensions_dialog import ensure_dimensions

        dlg = _part_search.SearchDialog(
            mainframe, _editor_db.TerminalsPage, mainframe.global_db.terminals_table, 'Add Terminal')

        part_id = None
        if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            part_id = dlg.GetValue()

        dlg.deleteLater()

        if part_id is None:
            return None

        part = mainframe.project.ptables.global_db.terminals_table[part_id]

        estimates, suggested = _terminal_handler.estimate_dimensions(mainframe, part)
        if not ensure_dimensions(mainframe, part, part.part_number, estimates, suggested):
            return None

        return part

    @classmethod
    @_check_types.do
    def _create_free(
        cls, mainframe: "_ui.MainFrame", part: "_global_terminal.Terminal",
        direction3d: tuple[float, float, float], direction_pegboard: tuple[float, float, float],
        place: Callable[[], tuple[tuple[float, float, float], tuple[float, float, float]]],
        position2d: tuple[float, float, float] = (0.0, 0.0, 0.0)
    ) -> "_terminal.Terminal":
        """
        Build a terminal that is not seated in any cavity.

        The terminal faces its +Z along the given directions and sits where ``place``
        says in 3D and on the peg board. In the schematic it sits at ``position2d`` and
        is drawn as a ring (see ``objects_schematic.terminal.Terminal``). It is added
        to the project and takes up any wires ending on it.

        ``place`` runs twice: once before the wrapper exists, so the terminal is never
        created at the origin, and again after it does, since ``Terminal.__init__``
        may only then assign a generic model to a part that had none and ``place`` may
        depend on the part's measured extent.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param part: Catalog terminal.
        :type part: :class:`~harness_designer.database.global_db.terminal.Terminal`

        :param direction3d: Direction the terminal faces in 3D.
        :type direction3d: tuple[float, float, float]

        :param direction_pegboard: Direction the terminal faces on the peg board.
        :type direction_pegboard: tuple[float, float, float]

        :param place: Returns ``((x, y, z), (px, py, pz))``, the 3D and peg board
                      positions.
        :type place: Callable[[], tuple[tuple[float, float, float], tuple[float, float, float]]]

        :param position2d: Schematic position.
        :type position2d: tuple[float, float, float]

        :returns: The new wrapper object.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal`
        """

        from .. import terminal as _terminal_facade

        ptables = mainframe.project.ptables

        (x, y, z), _ = place()
        point_db = ptables.pjt_points3d_table.insert(x, y, z)

        name = f'{part.manufacturer.name} {part.part_number}'
        point2d_db = ptables.pjt_points2d_table.insert(*position2d)
        db_obj = ptables.pjt_terminals_table.insert(
            part.db_id, name, point2d_db.db_id, point_db.db_id, None)

        # Written before anything reads the terminal's angles, so the row is
        # created already facing the right way (+Z is canonical forward).
        db_obj._update_angle3d(_angle.Angle.from_direction(np.array(direction3d)))  # NOQA
        db_obj._update_angle_pegboard(_angle.Angle.from_direction(np.array(direction_pegboard)))  # NOQA

        facade = _terminal_facade.Terminal(mainframe, db_obj, free=True)

        (x, y, z), (px, py, pz) = place()

        position = db_obj.position3d
        position += _point.Point(x, y, z) - position

        pegboard_position = db_obj.position_pegboard
        pegboard_position += _point.Point(px, py, pz) - pegboard_position

        mainframe.project.add_terminal(facade)
        facade.reconnect_free_wires()

        return facade

    @classmethod
    @_check_types.do
    def add_at_wire_end(
        cls, mainframe: "_ui.MainFrame", wire: "_wire.Wire", end_point: _point.Point
    ) -> _Union["_terminal.Terminal", None]:
        """
        Crimp a new terminal, not in any cavity, onto a free wire end.

        ``end_point`` is the actual point the caller picked (``pick_free_end``'s
        result, in whichever view the user used), not a ``'start'`` / ``'stop'``
        label. This method acts on all the wire's views at once, so which end that is
        gets resolved once, by comparing ``end_point`` with the wire's own 3D and peg
        board start points; only one can match.

        The terminal's back face centre lands on the wire's end in both the 3D and peg
        board views with its front facing away along the wire's last segment, and
        :meth:`~harness_designer.objects.terminal.Terminal.reconnect_free_wires` then
        attaches the wire (its end is at the terminal's wire side point, the same
        match a replacement terminal in a cavity gets). It finishes at once after a
        part is picked.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param wire: Wire to terminate.
        :type wire: :class:`~harness_designer.objects.wire.Wire`

        :param end_point: The free end that was picked.
        :type end_point: :class:`~harness_designer.geometry.point.Point`

        :returns: The new wrapper object, or ``None`` when that end is not free or a
                  dialog was cancelled.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal` | None
        """

        from ...handlers import terminal_handler as _terminal_handler

        wire_db = wire.db_obj
        is_start = end_point is wire_db.start_position3d or end_point is wire_db.start_position_pegboard

        sibling = wire.start_sibling if is_start else wire.stop_sibling

        if sibling is not None:
            return None

        part = cls._pick_free_part(mainframe)
        if part is None:
            return None

        @_check_types.do
        def _end_and_direction(
            waypoints: list, start_point: _point.Point, stop_point: _point.Point
        ) -> tuple[_point.Point, tuple[float, float, float]]:
            """
            Find the wire's end in one view and the direction leaving it.

            :param waypoints: The wire's waypoint rows in that view.
            :type waypoints: list

            :param start_point: The wire's start point in that view.
            :type start_point: :class:`~harness_designer.geometry.point.Point`

            :param stop_point: The wire's stop point in that view.
            :type stop_point: :class:`~harness_designer.geometry.point.Point`

            :returns: The end point and the unit direction pointing off the wire there.
            :rtype: tuple[:class:`~harness_designer.geometry.point.Point`,
                    tuple[float, float, float]]
            """

            if is_start:
                this_end = start_point

                if waypoints:
                    neighbor = waypoints[0].point
                else:
                    neighbor = stop_point
            else:
                this_end = stop_point

                if waypoints:
                    neighbor = waypoints[-1].point
                else:
                    neighbor = start_point

            return this_end, _terminal_handler.free_end_direction(this_end, neighbor)

        end3d, direction3d = _end_and_direction(
            wire_db.waypoints3d, wire_db.start_position3d, wire_db.stop_position3d)
        end_pegboard, direction_pegboard = _end_and_direction(
            wire_db.waypoints_pegboard, wire_db.start_position_pegboard,
            wire_db.stop_position_pegboard)

        @_check_types.do
        def _place() -> tuple[tuple[float, float, float], tuple[float, float, float]]:
            """
            Work out the terminal's 3D and peg board positions on the wire end.

            :returns: ``((x, y, z), (px, py, pz))``.
            :rtype: tuple[tuple[float, float, float], tuple[float, float, float]]
            """

            return (_terminal_handler.free_end_position(part, end3d, direction3d),
                    _terminal_handler.free_end_position(part, end_pegboard, direction_pegboard))

        # The ring goes where the wire already ends in the schematic, so its
        # wire attach point matches the wire's end for reconnect_free_wires.
        end2d = wire_db.start_position2d if is_start else wire_db.stop_position2d

        return cls._create_free(
            mainframe, part, direction3d, direction_pegboard, _place, end2d.as_float)

    @classmethod
    @_check_types.do
    def add_free(
        cls, mainframe: "_ui.MainFrame", view: str, mouse_pos: _point.Point
    ) -> _Union["_terminal.Terminal", None]:
        """
        Place a terminal on its own at an empty space right click.

        The terminal is not in a cavity or on a wire, and is not rotated. A 3D or peg
        board click puts it at the same spot on the floor plane (y = 0) in the other
        of those two, the way a placed housing does; views it was not placed in start
        at their origin.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param view: Which view was clicked: ``'3d'``, ``'pegboard'`` or
                     ``'schematic'``.
        :type view: str

        :param mouse_pos: Canvas position of the click.
        :type mouse_pos: :class:`~harness_designer.geometry.point.Point`

        :returns: The new wrapper object, or ``None`` when a dialog was cancelled.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal` | None
        """

        part = cls._pick_free_part(mainframe)
        if part is None:
            return None

        origin = (0.0, 0.0, 0.0)
        position2d = origin

        if view == '3d':
            cx, cy, cz = mainframe.editor3d.editor.camera.get_position_on_focal_plane(mouse_pos).as_float
            placement = ((cx, cy, cz), (cx, 0.0, cz))
        elif view == 'pegboard':
            cx, cy, cz = mainframe.editor_pegboard.editor.camera.screen_to_world(mouse_pos).as_float
            placement = ((cx, 0.0, cz), (cx, cy, cz))
        else:
            cx, _, cz = mainframe.editor2d.editor.camera.screen_to_world(mouse_pos).as_float
            placement = (origin, origin)
            position2d = (cx, 0.0, cz)

        @_check_types.do
        def _place() -> tuple[tuple[float, float, float], tuple[float, float, float]]:
            """
            Give the positions worked out from the click.

            :returns: ``((x, y, z), (px, py, pz))``.
            :rtype: tuple[tuple[float, float, float], tuple[float, float, float]]
            """

            return placement

        forward = (0.0, 0.0, 1.0)
        return cls._create_free(mainframe, part, forward, forward, _place, position2d)

    @classmethod
    @_check_types.do
    def start_add(
        cls, mainframe: "_ui.MainFrame", housing: _Union["_housing.Housing", None] = None,
        cavity: _Union["_cavity.Cavity", None] = None
    ) -> _Union["_terminal.Terminal", None]:
        """
        Add a terminal into a cavity, at once or with a placement session.

        There are three modes, matching
        ``handlers.terminal_handler.AddTerminalHandler``:

        * housing and cavity: The terminal is placed into that cavity at once; no
                              interactive session is armed.
        * housing only: Interactive, snapping only to that housing's empty cavities.
        * neither: Interactive, snapping to any empty cavity in the project.
                   Compatibility only decides the highlight colour, since many real
                   parts lack the catalog data to ever match.

        With a housing the part search dialog is always opened, seeded from the
        cavity or housing; without one the database editor's selection is used first.

        :param mainframe: Main application frame.
        :type mainframe: :class:`~harness_designer.ui.MainFrame`

        :param housing: Housing to add into, or ``None``.
        :type housing: :class:`~harness_designer.objects.housing.Housing` | None

        :param cavity: Cavity to add into, or ``None``.
        :type cavity: :class:`~harness_designer.objects.cavity.Cavity` | None

        :returns: The new wrapper object, or ``None`` when a dialog was cancelled.
        :rtype: :class:`~harness_designer.objects.terminal.Terminal` | None
        """

        from ...handlers import terminal_handler as _terminal_handler
        from ...ui.dialogs import part_search as _part_search
        from ...ui import editor_db as _editor_db

        canvas = mainframe.editor3d.editor

        if housing is not None and cavity is not None:
            initial_params = cls._search_params_for_cavity(mainframe, housing, cavity)
        elif housing is not None:
            initial_params = cls._search_params_for_housing(mainframe, housing)
        else:
            initial_params = None

        # Mode 3 checks the editor DB first; modes 1 & 2 always open the dialog.
        if housing is None:
            part_id = mainframe.editor_db.editor.terminals.GetSelection()
        else:
            part_id = None

        if part_id is None:
            dlg = _part_search.SearchDialog(
                mainframe, _editor_db.TerminalsPage, mainframe.global_db.terminals_table,
                'Add Terminal', initial_params=initial_params)

            if dlg.exec() == QtWidgets.QDialog.DialogCode.Accepted:
                part_id = dlg.GetValue()

            dlg.deleteLater()

            if part_id is None:
                return None

        ptables = mainframe.project.ptables
        part = ptables.global_db.terminals_table[part_id]

        from ...ui.dialogs.dimensions_dialog import ensure_dimensions
        estimates, suggested = _terminal_handler.estimate_dimensions(mainframe, part)
        if not ensure_dimensions(mainframe, part, part.part_number, estimates, suggested):
            return None

        name = f'{part.manufacturer.name} {part.part_number}'

        from .. import terminal as _terminal_facade
        from ...handlers import handler_base as _handler_base

        if cavity is not None:
            # Mode 1 -- immediate, synchronous, no interactive session.
            pjt_cavity = cavity.db_obj
            is_male = _terminal_handler._resolve_is_male(part, pjt_cavity.housing.part)  # NOQA

            # Terminal.__init__ assigns a generic stand-in model to a part
            # that has none. The position seeded below is measured before
            # that happens (no model -> symmetric split of the catalog
            # length), so it has to be recomputed once the facade exists.
            had_model = part.model3d is not None

            if is_male:
                tx, ty, tz = _terminal_handler._male_terminal_position(part, pjt_cavity)  # NOQA
            else:
                tx, ty, tz = _terminal_handler._female_terminal_position(part, pjt_cavity)  # NOQA

            point_db = ptables.pjt_points3d_table.insert(tx, ty, tz)
            db_obj = ptables.pjt_terminals_table.insert(
                part_id, name, None, point_db.db_id, pjt_cavity.db_id)

            facade = _terminal_facade.Terminal(mainframe, db_obj)
            _handler_base.HandlerBase.set_angle_from_cavity(facade, pjt_cavity)

            # Peg-board equivalent of the position3d seed above -- same
            # reasoning as position3d itself: this terminal needs its own
            # real, absolute position_pegboard the moment it's seated, not
            # just whatever PJTHousing._update_position_pegboard's cascade
            # happens to leave it at on a later housing move (that only
            # ever adds a delta, it never seeds an initial absolute
            # value). Confirmed 2026-09-11 (Kevin).
            if is_male:
                px, py, pz = _terminal_handler._male_terminal_position_pegboard(part, pjt_cavity)  # NOQA
            else:
                px, py, pz = _terminal_handler._female_terminal_position_pegboard(part, pjt_cavity)  # NOQA

            pegboard_position = db_obj.position_pegboard
            pegboard_position += _point.Point(px, py, pz) - pegboard_position

            if not had_model and part.model3d is not None:
                _terminal_handler.reposition_from_model(db_obj)

            mainframe.project.add_terminal(facade)
            facade.reconnect_free_wires()
            return facade

        preview_material = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.preview_color))
        compat_highlight = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.splice_highlight))
        plain_highlight = _materials.Plastic(
            _color.Color(*_config.Config.colors.add_object.housing_highlight))

        project_cavities = []

        if housing is not None:
            # Mode 2 -- floating preview, snaps only to this housing's cavities.
            is_male = _terminal_handler._resolve_is_male(part, housing.db_obj.part)  # NOQA

            for cav in housing.cavities:
                if cav.db_obj.terminal is not None:
                    continue

                cav.identify(compat_highlight)
                project_cavities.append(cav)
        else:
            # Mode 3 -- floating preview, snaps to any empty cavity in the
            # project. Compatibility (compat_terminals/terminal_sizes/blade
            # size+gender) only decides the highlight color (compat_highlight
            # vs plain_highlight) -- it's advisory, not a snap gate, since
            # many real parts are missing enough DB data to ever match it,
            # which would otherwise make plenty of genuinely empty cavities
            # permanently unsnappable. Mirrors add_handlers.editor_schematic.
            # terminal's own Mode 3 ("every empty cavity project-wide").
            is_male = _terminal_handler._resolve_is_male(part)  # NOQA
            part_number = part.part_number
            blade_size = part.blade_size
            part_gender_id = part.gender_id

            for cav in mainframe.project.cavities:
                if cav.db_obj.terminal is not None:
                    continue

                g_cavity = cav.db_obj.part
                g_housing = cav.db_obj.housing.part

                compat = g_cavity.compat_terminals
                if any(t.part_number == part_number for t in compat):
                    cav.identify(compat_highlight)
                    project_cavities.append(cav)
                    continue

                gender_match = (g_housing.gender_id == part_gender_id)
                terminal_sizes = g_cavity.terminal_sizes

                if (
                    terminal_sizes and blade_size and
                    blade_size in terminal_sizes and gender_match
                ):
                    cav.identify(compat_highlight)
                    project_cavities.append(cav)
                    continue

                if not terminal_sizes and gender_match and blade_size:
                    max_dim = max(g_cavity.width or 0.0, g_cavity.height or 0.0)
                    if max_dim > 0.0 and blade_size <= max_dim:
                        cav.identify(compat_highlight)
                        project_cavities.append(cav)
                        continue

                cav.identify(plain_highlight)
                project_cavities.append(cav)

        pos_obj = ptables.pjt_points3d_table.insert(0, 0, 0)
        db_obj = ptables.pjt_terminals_table.insert(part_id, name, None, pos_obj.db_id, None)

        facade = _terminal_facade.Terminal(mainframe, db_obj)
        facade.identify(preview_material)

        from ...add_handlers.editor_3d import terminal as _add_terminal

        handler = _add_terminal.Terminal(canvas, facade, part, project_cavities, is_male)
        facade.obj3d._active_handler = handler  # NOQA
        canvas.active_handler_obj = facade.obj3d

        return facade

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: _interaction.MouseInteraction, clicked_object: _Union["_ObjectBase", None]
    ) -> bool:
        """
        Route a mouse event to the placement session or to the base handling.

        While a session armed by :meth:`start_add` is active the event goes to it, and
        the session is dropped once it has finished. Otherwise the generic drag and
        rotation handling of
        :class:`~harness_designer.objects.objects_3d.base_3d.Base3D` applies.

        :param last_pos: Mouse position at the previous event.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Mouse position of this event.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved since the button went down.
        :type had_motion: bool

        :param interaction_type: Which mouse event this is.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Wrapper object under the mouse, or ``None``.
        :type clicked_object: :class:`~harness_designer.objects.ObjectBase` | None

        :returns: ``True`` when the event was consumed.
        :rtype: bool
        """

        from ...add_handlers.editor_3d import terminal as _add_terminal  # NOQA -- avoid a cycle at import time

        if isinstance(self._active_handler, _add_terminal.Terminal):
            # A local reference, not another read of self._active_handler
            # below -- a CANCEL can delete this object's own facade,
            # whose generic delete() sees self._active_handler is this
            # same handler and clears it right there, before this call
            # even returns (see objects_3d.wire.Wire.handle_interaction).
            handler = self._active_handler
            handled = handler(
                last_pos, current_pos, had_motion, interaction_type, clicked_object)

            if handler.is_finished and self._active_handler is handler:
                self._active_handler = None

            return handled

        return super().handle_interaction(
            last_pos, current_pos, had_motion, interaction_type, clicked_object)

    @_check_types.do
    def get_context_menu(self) -> "TerminalMenu":
        """
        Build the right click menu for this terminal.

        :returns: A new menu bound to this view.
        :rtype: :class:`TerminalMenu`
        """

        return TerminalMenu(self.mainframe.editor3d.editor, self)


class TerminalMenu(QtWidgets.QMenu):
    """
    The right click menu of a terminal in the 3D editor.

    Offers Add Wire, Add Seal, the rotate and mirror submenus, Trace Circuit,
    Select, Clone, Delete and Properties.
    """

    @_check_types.do
    def __init__(self, canvas: "_editor_3d.Editor3DPanel", selected: "Terminal"):
        """
        Build the menu entries.

        :param canvas: The 3D editor's canvas panel.
        :type canvas: :class:`~harness_designer.ui.editor_3d.editor_3d.Editor3DPanel`

        :param selected: The terminal view the menu was opened on.
        :type selected: :class:`Terminal`
        """

        QtWidgets.QMenu.__init__(self)
        self.canvas = canvas
        self.selected = selected

        action = self.addAction('Add Wire')
        action.triggered.connect(self.on_add_wire)

        action = self.addAction('Add Seal')
        action.triggered.connect(self.on_add_seal)

        self.addSeparator()

        rotate_menu = _context_menus.Rotate3DMenu(canvas, selected.parent)
        self.addMenu(rotate_menu)

        mirror_menu = _context_menus.Mirror3DMenu(canvas, selected.parent)
        self.addMenu(mirror_menu)

        self.addSeparator()
        action = self.addAction('Trace Circuit')
        action.triggered.connect(self.on_trace_circuit)

        action = self.addAction('Select')
        action.triggered.connect(self.on_select)

        action = self.addAction('Clone')
        action.triggered.connect(self.on_clone)

        self.addSeparator()
        action = self.addAction('Delete')
        action.triggered.connect(self.on_delete)

        self.addSeparator()
        action = self.addAction('Properties')
        action.triggered.connect(self.on_properties)

    @_check_types.do
    def on_add_wire(self) -> None:
        """
        Start placing a wire pinned to this terminal's attach point.

        The part search dialog (pre-filtered to wires whose diameter fits) opens
        straight away, the same as the pinned Add Wire of a cavity or splice. It is
        deferred until the menu has closed.
        """

        from . import wire as _wire_3d

        mainframe = self.selected.mainframe
        terminal_obj = self.selected.parent

        @_check_types.do
        def _do() -> None:
            """
            Run the wire's placement start for this terminal.
            """

            _wire_3d.Wire.start_add(mainframe, terminal=terminal_obj)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_add_seal(self) -> None:
        """
        Attach a seal to this terminal.
        """

        from . import seal as _seal_3d

        mainframe = self.selected.mainframe
        terminal = self.selected.parent

        @_check_types.do
        def _do() -> None:
            """
            Run the seal's placement start for this terminal.
            """

            _seal_3d.Seal.start_add(mainframe, terminal=terminal)

        QtCore.QTimer.singleShot(0, _do)

    @_check_types.do
    def on_trace_circuit(self) -> None:
        """
        Highlight every object on this terminal's circuit.
        """

        _menu_ops.trace_circuit(self.selected)

    @_check_types.do
    def on_select(self) -> None:
        """
        Make this terminal the active selection in all of the editors.
        """

        _menu_ops.select_object(self.selected)

    @_check_types.do
    def on_clone(self) -> None:
        """
        Arm clone mode using this terminal as the template.
        """

        _menu_ops.clone_object(self.selected)

    @_check_types.do
    def on_delete(self) -> None:
        """
        Delete this terminal from the project.
        """

        _menu_ops.delete_object(self.selected)

    @_check_types.do
    def on_properties(self) -> None:
        """
        Open the properties dialog for this terminal.
        """

        _menu_ops.show_properties(self.selected)
