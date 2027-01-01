# © 2025-2026 Kevin G. Schlosser

"""Blue "this is where the selected wire goes" highlight for the Peg Board
Editor.

Selecting a wire row in ANY peg-board wire table (housing, bundle or
transition) lights up everything that wire touches, so a transition's one
table can show which branch each wire goes through:

- the wire itself, if it is visible in the peg-board view -- otherwise the
  bundle(s) it is routed through (a wire inside a bundle isn't drawn; the
  bundle is)
- the CABLE the wire is a lead of (a conductor's piece of wire), or the bundle(s)/branches that cable is
  routed through, from ``pjt_cable_paths``
- each transition BRANCH the wire is routed through -- never the whole
  transition, only its branches
- the wire's end parts: the housing when the terminal is seated in one,
  the terminal itself when it isn't

- every member of the wire's circuit, in all three editors, through
  ``Circuit.highlight`` (applied first, so the blue above wins on the objects
  both touch)

The selection can start in a wire table or on a cable of a concentric section
widget; either way the wire is selected in every wire table and every section
of the editor.

Bundle and branch membership is read from ``pjt_wire_paths`` (the
``bundle_id``/``transition_branch_id`` tags on a wire's route rows), the
same source ``PJTBundle``/``PJTTransitionBranch`` use to list a table's
wires, so the highlight and the table rows always agree.

Objects are lit through their existing ``identify()`` override (the same
mechanism the add handlers use for hover highlights); a transition branch
through ``Transition.highlight_branch()``. One instance per editor
(``EditorPegboard.wire_highlight``) holds the current highlight so a new
selection, or clearing the selection, can undo it.
"""

from typing import TYPE_CHECKING, Union as _Union

from ...gl import materials as _materials
from ... import color as _color
from ... import config as _config
from ... import check_types as _check_types
from . import wire_drop as _wire_drop
from ...crash_dump import Attr, capturable


if TYPE_CHECKING:
    from .. import object_base as _object_base
    from .. import circuit as _circuit
    from ...ui import editor_pegboard as _editor_pegboard
    from ...database import project_db as _project_db
    from . import base_pegboard as _base_pegboard
    from . import transition as _transition


Config = _config.Config.editor_pegboard


@capturable(severity=2)
class WireHighlight:
    """
    The peg board editor's single current wire highlight.

    There is one per editor. It remembers what it lit, so a new selection or a
    cleared one can undo it. See the module docstring for what gets lit.
    """

    # Not a BaseVar descendant, so there's no ancestor severity to
    # inherit -- explicit severity=2 above matches the level a
    # render-failure dump actually triggers at (see crash_dump's own
    # module docstring / MEMORY.md).
    __dump_schema__ = (
        Attr('_owner', severity=2),
        Attr('_objects', severity=2),
        Attr('_transitions', severity=2),
        Attr('_circuit', severity=2),
    )

    @_check_types.do
    def __init__(self, editor: "_editor_pegboard.EditorPegboard"):
        """
        Start with nothing highlighted.

        :param editor: The peg board editor to repaint after a change.
        :type editor: :class:`~harness_designer.ui.editor_pegboard.editor_pegboard.EditorPegboard`
        """

        self._editor = editor
        self._owner: _Union["_base_pegboard.BasePegboard", None] = None
        self._objects: list["_base_pegboard.BasePegboard"] = []
        self._transitions: list["_transition.Transition"] = []
        self._circuit: _Union["_circuit.Circuit", None] = None

    @_check_types.do
    def show(self, owner: "_base_pegboard.BasePegboard", ptables: "_project_db.PJTTables", wire_id: _Union[bytes, list[bytes]]) -> None:
        """
        Highlight everything the given wires touch, replacing any current highlight.

        The circuits are lit first: an object holds one override material, so the blue
        applied afterwards wins on the wire, bundle and end parts. The first wire is
        also selected in the concentric section widgets.

        :param owner: Whoever is asking (the table the selection was made in). Only
                      that owner can later :meth:`clear` it.
        :type owner: :class:`~harness_designer.objects.objects_pegboard.base_pegboard.BasePegboard`

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param wire_id: The selected ``pjt_wires`` row id, or the ids of every wire a
                        selected row stands for (the pieces of a conductor, the wires
                        of a cable).
        :type wire_id: bytes | list[bytes]
        """

        self._undo()
        self._owner = owner

        material = _materials.Glowing(_color.Color(*Config.wire_highlight_color))
        wire_ids = [wire_id] if isinstance(wire_id, bytes) else list(wire_id)

        # the circuit goes first: an object holds one override material, so the blue lit below wins over the
        # circuit material on the wire, bundle and end parts
        for one in wire_ids:
            self._light_circuit(ptables, one)

        lit_cables: set[bytes] = set()

        for one in wire_ids:
            self._light_wire_or_bundles(ptables, one, material)
            self._light_branches(ptables, one, material)
            self._light_ends(ptables, one, material)
            self._light_cable(ptables, one, material, lit_cables)

        self._select_in_sections(wire_ids[0] if wire_ids else None)

        self._editor.Refresh()

    @_check_types.do
    def show_cable(self, owner: "_base_pegboard.BasePegboard", ptables: "_project_db.PJTTables", cable_id: bytes) -> None:
        """
        Highlight a cable: itself when it shows on the board, else its bundles.

        For a cable picked as a whole, in a concentric section widget. Its circuits
        are its conductors' and are not lit.

        :param owner: Whoever is asking; see :meth:`clear`.
        :type owner: :class:`~harness_designer.objects.objects_pegboard.base_pegboard.BasePegboard`

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param cable_id: The ``pjt_cables`` row id.
        :type cable_id: bytes
        """

        self._undo()
        self._owner = owner

        material = _materials.Glowing(_color.Color(*Config.wire_highlight_color))
        self._light_cable_row(ptables, cable_id, material)
        self._select_in_sections(cable_id)
        self._editor.Refresh()

    @_check_types.do
    def clear(self, owner: "_base_pegboard.BasePegboard") -> None:
        """
        Remove the highlight, but only for the one that made it.

        :param owner: Whoever is asking to clear.
        :type owner: :class:`~harness_designer.objects.objects_pegboard.base_pegboard.BasePegboard`
        """

        if owner is not self._owner:
            return

        self.clear_all()

    @_check_types.do
    def clear_all(self) -> None:
        """
        Remove the highlight whoever made it, and redraw.

        It is for a selection cleared somewhere other than its owner, such as clicking
        off the cable in a concentric section widget while a wire table made the
        highlight.
        """

        self._undo()
        self._select_in_sections(None)
        self._editor.Refresh()

    @_check_types.do
    def _select_in_sections(self, wire_id: _Union[bytes, None]) -> None:
        """
        Select a wire's cable in every concentric section widget of this editor.

        :param wire_id: The ``pjt_wires`` row id, or None to clear their selection.
        :type wire_id: bytes | None
        """

        for section in _wire_drop.targets():
            if section.pegboard is self._editor:
                section.select_wire(wire_id)

    @_check_types.do
    def _undo(self) -> None:
        """
        Restore everything that was lit and forget the owner.

        Deleted objects are skipped. A circuit that is also selected (in the object
        browser or circuit editor) keeps its own highlight.
        """

        for obj in self._objects:
            if not obj.parent._deleted:  # NOQA
                obj.identify(None)

        for transition in self._transitions:
            if not transition.parent._deleted:  # NOQA
                transition.clear_branch_highlights()

        self._objects = []
        self._transitions = []
        self._owner = None

        if self._circuit is not None:
            if not self._circuit._deleted:  # NOQA
                # a circuit that is also selected (object browser, circuit editor) keeps its own highlight
                self._circuit.highlight(self._circuit.is_selected)

            self._circuit = None

    @_check_types.do
    def _light_circuit(self, ptables: "_project_db.PJTTables", wire_id: bytes) -> None:
        """
        Light every member of a wire's circuit in all three editors.

        A wire with no circuit lights nothing.

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param wire_id: The ``pjt_wires`` row id.
        :type wire_id: bytes
        """

        circuit_row = ptables.pjt_wires_table[wire_id].circuit
        if circuit_row is None:
            return

        circuit = circuit_row.get_object()
        if circuit is None:
            return

        circuit.highlight(True)
        self._circuit = circuit

    @_check_types.do
    def _add_object(self, facade: _Union["_object_base.ObjectBase", None],
                    material: _materials.GLMaterial) -> None:
        """
        Light an object's peg board view and remember it for undoing.

        :param facade: Object to light. None, or one without a peg board view, is
                       skipped.
        :type facade: :class:`~harness_designer.objects.object_base.ObjectBase` | None

        :param material: Highlight material.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial`
        """

        if facade is None or facade.objpegboard is None:
            return

        facade.objpegboard.identify(material)
        self._objects.append(facade.objpegboard)

    @_check_types.do
    def _light_wire_or_bundles(self, ptables: "_project_db.PJTTables", wire_id: bytes,
                               material: _materials.GLMaterial) -> None:
        """
        Light the wire, or the bundles it runs through when it is not visible.

        A wire inside a bundle is not drawn; the bundle is.

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param wire_id: The ``pjt_wires`` row id.
        :type wire_id: bytes

        :param material: Highlight material.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial`
        """

        wire_facade = ptables.pjt_wires_table[wire_id].get_object()

        if wire_facade is not None and wire_facade.objpegboard is not None:
            if wire_facade.objpegboard.is_visible:
                self._add_object(wire_facade, material)
                return

        for bundle_id in ptables.pjt_wire_paths_table.bundle_ids_for_wire(wire_id):
            self._add_object(ptables.pjt_bundles_table[bundle_id].get_object(), material)

    @_check_types.do
    def _light_cable(self, ptables: "_project_db.PJTTables", wire_id: bytes, material: _materials.GLMaterial,
                     lit_cables: set[bytes]) -> None:
        """
        Light the cable a wire is a lead (or a piece of a lead) of.

        The cable is one of the components the wire runs through. It is lit itself when
        visible on the board, otherwise the bundles its route is in (a cable inside a
        bundle is not drawn), plus the transition branches its route passes, like a
        plain wire. A wire that is not a cable's lead does nothing.

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param wire_id: The ``pjt_wires`` row id.
        :type wire_id: bytes

        :param material: Highlight material.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial`

        :param lit_cables: Ids of the cables already lit, added to here, so a cable is
                           lit once however many of its wires are selected.
        :type lit_cables: set[bytes]
        """

        conductor_id = ptables.pjt_wires_table[wire_id].cable_conductor_id
        if conductor_id is None:
            return

        cable_id = ptables.pjt_cable_conductors_table[conductor_id].cable_id
        if cable_id in lit_cables:
            return

        lit_cables.add(cable_id)
        self._light_cable_row(ptables, cable_id, material)

    @_check_types.do
    def _light_cable_row(self, ptables: "_project_db.PJTTables", cable_id: bytes, material: _materials.GLMaterial) -> None:
        """
        Light a cable, or the bundles it is in when it is not drawn on the board.

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param cable_id: The ``pjt_cables`` row id.
        :type cable_id: bytes

        :param material: Highlight material.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial`
        """

        cable_facade = ptables.pjt_cables_table[cable_id].get_object()

        if cable_facade is not None and cable_facade.objpegboard is not None and cable_facade.objpegboard.is_visible:
            self._add_object(cable_facade, material)
        else:
            bundle_ids = set(ptables.pjt_cable_paths_table.bundle_ids_for_wire(cable_id))
            bundle_ids.update(ptables.pjt_bundle_cables_table.bundle_ids_for_cable(cable_id))

            for bundle_id in bundle_ids:
                self._add_object(ptables.pjt_bundles_table[bundle_id].get_object(), material)

        self._light_branches(ptables, cable_id, material, ptables.pjt_cable_paths_table)

    @_check_types.do
    def _light_branches(self, ptables: "_project_db.PJTTables", wire_id: bytes,
                        material: _materials.GLMaterial, paths_table=None) -> None:
        """
        Light each transition branch a route passes through.

        Only the branch is lit, never the transition's hub or body.

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param wire_id: Id of the wire, or of the cable when *paths_table* is the
                        cable route table.
        :type wire_id: bytes

        :param material: Highlight material.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial`

        :param paths_table: Route table to read; None means the wires' table. A cable's
                            is ``pjt_cable_paths``.
        :type paths_table: :class:`~harness_designer.database.project_db.pjt_wire_path.PJTWirePathsTable` |
                           :class:`~harness_designer.database.project_db.pjt_cable_path.PJTCablePathsTable` |
                           None
        """

        if paths_table is None:
            paths_table = ptables.pjt_wire_paths_table

        for branch_id in paths_table.transition_branch_ids_for_wire(wire_id):
            branch = ptables.pjt_transition_branches_table[branch_id]

            transition_facade = branch.transition.get_object()
            if transition_facade is None or transition_facade.objpegboard is None:
                continue

            transition = transition_facade.objpegboard

            for peg_branch in transition.branches:
                if peg_branch.db_obj is None or peg_branch.db_obj.db_id != branch.db_id:
                    continue

                transition.highlight_branch(peg_branch, material)

                if transition not in self._transitions:
                    self._transitions.append(transition)

    @_check_types.do
    def _light_ends(self, ptables: "_project_db.PJTTables", wire_id: bytes,
                    material: _materials.GLMaterial) -> None:
        """
        Light what each end of a wire is attached to.

        That is the housing the terminal is seated in, or the terminal itself when it
        is in no housing. The ends are matched to terminals by their 3D points.

        :param ptables: The project's tables.
        :type ptables: :class:`~harness_designer.database.project_db.pjt_bases.PJTTables`

        :param wire_id: The ``pjt_wires`` row id.
        :type wire_id: bytes

        :param material: Highlight material.
        :type material: :class:`~harness_designer.gl.materials.material.GLMaterial`
        """

        wire = ptables.pjt_wires_table[wire_id]

        for point_id in (wire.start_position3d_id, wire.stop_position3d_id):
            if point_id is None:
                continue

            for row in ptables.pjt_terminals_table.select('id', attach_point3d_id=point_id):
                terminal = ptables.pjt_terminals_table[row[0]]
                cavity_id = terminal.cavity_id

                if cavity_id is None:
                    self._add_object(terminal.get_object(), material)
                else:
                    housing = ptables.pjt_cavities_table[cavity_id].housing
                    self._add_object(housing.get_object(), material)
