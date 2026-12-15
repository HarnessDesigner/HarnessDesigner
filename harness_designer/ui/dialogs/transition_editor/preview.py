# © 2025-2026 Kevin G. Schlosser

"""The transition editor dialog's own live-preview facade.

Per the user's own steer (2026-09-27): ``ui/dialogs/part_orientation.py``
doesn't reuse a concrete class like ``objects_3d.housing.Housing`` for its
own preview because THAT dialog previews every catalog part type
generically -- its ``PartModel3D`` is a parallel, from-scratch ``Base3D``
subclass out of necessity. This dialog deals with transitions
specifically, so ``PreviewTransition3D`` below SUBCLASSES
``objects_3d.transition.Transition`` directly (not a parallel facade) --
overriding only what actually differs (its ``__init__``, to source data
from a catalog ``Transition``/``TransitionBranch`` part instead of a
placed ``PJTTransition``): ``build()``, ``_update_angle``/
``_update_position``, and every rendering/hit-testing/AABB-OBB
mechanism are all inherited UNCHANGED.

Never moves or rotates on its own (always the origin, identity angle) --
inherited ``build()``'s delta-transform bookkeeping around
``self._position``/``self._angle`` degenerates to a no-op against those,
so nothing needed overriding there either.
"""

from typing import TYPE_CHECKING

from ....objects import ObjectBase as _ObjectBase
from ....objects.objects_3d import base_3d as _base_3d
from ....objects.objects_3d import transition as _transition_3d
from ....gl import vbo as _vbo
from ....gl import materials as _materials
from ....geometry import point as _point
from ....geometry import angle as _angle
from ....gl.canvas_base import interaction as _interaction
from .... import check_types as _check_types

if TYPE_CHECKING:
    from ....database.global_db import transition as _g_transition
    from . import dialog as _dialog


class PreviewTransition(_ObjectBase):
    """
    Non-selectable scene wrapper of the transition preview.

    It plays the same role as ``PartModel`` in ``part_orientation.py``.

    * obj3d: The :class:`PreviewTransition3D` that is drawn.
    * dialog: The owning dialog.
    """

    obj3d: "PreviewTransition3D" = None

    @_check_types.do
    def __init__(self, dialog: "_dialog.TransitionEditorDialog", part: "_g_transition.Transition"):
        """
        Create the 3D preview and add it to the dialog's scene.

        :param dialog: Dialog that owns the scene.
        :type dialog: :class:`~harness_designer.ui.dialogs.transition_editor.dialog.TransitionEditorDialog`

        :param part: Catalog transition to show.
        :type part: :class:`~harness_designer.database.global_db.transition.Transition`
        """

        super().__init__(dialog, None)
        self.dialog = dialog
        self.obj3d = PreviewTransition3D(self, part)

        dialog.add_object(self)

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Ignore selection requests, the preview cannot be selected.

        :param flag: Requested selection state, not used.
        :type flag: bool
        """

        pass

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing, the preview has no project data to delete.
        """

        pass

    @_check_types.do
    def close(self) -> None:
        """
        Do nothing.
        """

        pass


class PreviewTransition3D(_transition_3d.Transition):
    """
    3D view of a catalog transition.

    Built directly from a catalog ``Transition`` and its ``TransitionBranch``
    rows, never from a ``PJTTransition``.  It subclasses the real 3D transition
    and overrides only what differs, so building, rendering and hit testing are
    inherited.
    """

    @_check_types.do
    def __init__(self, parent: PreviewTransition, part: "_g_transition.Transition"):
        """
        Build the transition body at the origin from a catalog part.

        No ``PJTTransitionBranch`` rows exist: each branch starts at the
        catalog's own minimum diameter, the same default the branches of a newly
        placed transition start at.  ``Transition.__init__`` is specific to
        ``PJTTransition``, so ``Base3D.__init__`` is called directly instead.

        :param parent: The owning preview wrapper.
        :type parent: :class:`PreviewTransition`

        :param part: Catalog transition to show.
        :type part: :class:`~harness_designer.database.global_db.transition.Transition`
        """

        self._part = part
        self.branch_count = part.branch_count

        angle = _angle.Angle()
        position = _point.Point(0.0, 0.0, 0.0)
        material = _materials.Rubber(part.color.ui)

        # No PJTTransitionBranch rows at all -- Branch's own db_obj=None
        # allowance (see its __init__'s docstring) is exactly what lets
        # this preview exist with no placed transition; each branch's
        # diameter is seeded at the catalog's own min_dia (Branch.
        # __init__'s own fallback for a None db_obj), the same default a
        # brand-new real placement's branches start at (see Transition.
        # start_add).
        branch_db_objs = [None] * part.branch_count

        # Highlight overrides -- see Transition.__init__'s own comment;
        # this bypasses that method entirely (see the Base3D.__init__
        # call below), so it must be set up here too.
        self._branch_materials: dict[int, _materials.GLMaterial] = {}

        with parent.dialog.context:
            self._body = _transition_3d._Body(part, branch_db_objs)  # NOQA -- same module family, private by convention only
            self._body.apply_transform(position, angle)

        scale = _point.Point(1.0, 1.0, 1.0)

        # Deliberately calls Base3D.__init__ directly, NOT super().__init__
        # (which would resolve to Transition.__init__, the PJTTransition-
        # specific one this class exists to bypass) -- this reaches exactly
        # the same point in construction Transition.__init__ itself does,
        # just fed from a catalog part instead of a PJTTransition.
        _base_3d.Base3D.__init__(self, parent, part, self._body, angle, position, scale, material)
        self._is_visible = True

    @_check_types.do
    def set_selected(self, flag: bool) -> None:
        """
        Ignore selection requests.

        :param flag: Requested selection state, not used.
        :type flag: bool
        """

        pass

    @_check_types.do
    def delete(self) -> None:
        """
        Do nothing, the preview has no project data to delete.
        """

        pass

    @_check_types.do
    def handle_interaction(
        self, last_pos: _point.Point, current_pos: _point.Point, had_motion: bool,
        interaction_type: "_interaction.MouseInteraction", clicked_object
    ) -> bool:
        """
        Refuse all mouse interaction.

        The preview is never dragged or rotated by a click in the dialog's
        canvas: it always sits at the origin and the camera is how it is looked
        at from other angles.  Branch level drag interaction
        (``TRANSITION_EDITOR_DIALOG.md`` stage 6) is a separate, later concern
        from the whole object drag that ``Base3D`` would otherwise offer.

        :param last_pos: Previous mouse position, not used.
        :type last_pos: :class:`~harness_designer.geometry.point.Point`

        :param current_pos: Current mouse position, not used.
        :type current_pos: :class:`~harness_designer.geometry.point.Point`

        :param had_motion: Whether the mouse moved, not used.
        :type had_motion: bool

        :param interaction_type: Kind of interaction, not used.
        :type interaction_type: :class:`~harness_designer.gl.canvas_base.interaction.MouseInteraction`

        :param clicked_object: Object under the mouse, not used.
        :type clicked_object: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :returns: Always ``False``.
        :rtype: bool
        """

        return False

    @_check_types.do
    def rebuild(self, part: "_g_transition.Transition") -> None:
        """
        Rebuild the mesh from the part's current branch data.

        When the branch count changed, ``self._body.branches`` has the wrong
        length and is rebuilt from scratch first: ``build()`` only repositions
        and resizes the branches it already holds, which is all a placed
        transition needs since its branch count cannot change, but editing
        ``branch_count`` is one of this dialog's purposes.  ``build()`` then
        redoes the same work once more, which is harmless and simpler than
        duplicating its extraction logic here.

        The part's shared body VBO is evicted from the pool first.  Unlike with
        a placed ``PJTTransition``, this dialog is the one place where a catalog
        part's bulb geometry (offset, angle, bulb length, bulb offset, maximum
        diameter) can change under an unchanged ``part_number``, and the cached
        mesh would otherwise be reused.  Evicting is harmless if nothing was
        cached.

        :param part: Transition to rebuild from.
        :type part: :class:`~harness_designer.database.global_db.transition.Transition`
        """

        self._part = part
        _vbo.PooledVBOHandler.evict(part.part_number + ':transition')

        if len(self._body.branches) != part.branch_count:
            self._body.rebuild(part, [None] * part.branch_count)
            self.branch_count = part.branch_count

        self.build()
