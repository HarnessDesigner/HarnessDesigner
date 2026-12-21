# © 2025-2026 Kevin G. Schlosser

"""
Rows of the project's 3D point table (``pjt_points3d``).

A 3D point row is the stored form of a waypoint or anchor position. Each row
owns, on demand, a live
:class:`~harness_designer.geometry.point.Point` that writes its moves back to
the database.
"""

from typing import Iterable as _Iterable

from .pjt_bases import PJTEntryBase, PJTTableBase, DefaultStoredValue, DefaultStoredValueType
from ...geometry import point as _point
from ... import check_types as _check_types
from ...crash_dump import capturable, dump_property


class PJTPoints3DTable(PJTTableBase):
    """
    Table of the project's 3D points (``pjt_points3d``).
    """

    __table_name__ = 'pjt_points3d'

    @_check_types.do
    def _table_needs_update(self) -> bool:
        """
        Return whether the table is out of step with its schema.

        :returns: The result of the schema definition's ``is_ok`` check.
        :rtype: bool
        """

        from ..create_database import points3d

        return points3d.pjt_table.is_ok(self)

    @_check_types.do
    def _add_table_to_db(self) -> None:
        """
        Create the ``pjt_points3d`` table in the database.
        """

        from ..create_database import points3d

        points3d.pjt_table.add_to_db(self)

    @_check_types.do
    def _update_table_in_db(self) -> None:
        """
        Bring the existing table's fields up to the current schema.
        """

        from ..create_database import points3d

        points3d.pjt_table.update_fields(self)

    @_check_types.do
    def __iter__(self) -> _Iterable["PJTPoint3D"]:
        """
        Iterate over the 3D point rows of the open project.

        :returns: Yields one :class:`PJTPoint3D` per row.
        :rtype: Iterable[PJTPoint3D]
        """

        for db_id in PJTTableBase.__iter__(self):
            point = PJTPoint3D(self, db_id)
            yield point

    @_check_types.do
    def __getitem__(self, item: int | bytes | str) -> "PJTPoint3D":
        """
        Return the point row with the given database id.

        :param item: Row id to look up. A ``str`` is always rejected.
        :type item: int | bytes | str

        :returns: The matching row.
        :rtype: :class:`PJTPoint3D`

        :raises KeyError: ``item`` is not an ``int`` or ``bytes``.

        :raises IndexError: No row has that id.
        """

        if isinstance(item, (int, bytes)):
            if item in PJTPoint3D or item in self:
                return PJTPoint3D(self, item)

            raise IndexError(str(item))

        raise KeyError(item)

    @_check_types.do
    def get_many(self, db_ids: list[bytes]) -> list["PJTPoint3D"]:
        """
        Return the point rows with the given ids, reading their columns from the cache in one call.

        The same as ``[table[db_id] for db_id in db_ids]``, except that the x, y, z and ``parent_point_id`` of the rows
        are read together and handed to each row (one that already has its own copy keeps it), so a row does not read
        them one column at a time when its point is built.

        :param db_ids: The rows' ids.
        :type db_ids: list[bytes]

        :returns: The rows, in the order of *db_ids*.
        :rtype: list[:class:`PJTPoint3D`]

        :raises IndexError: A row does not exist.
        """

        rows = self.read_many(['x', 'y', 'z', 'parent_point_id'], db_ids)
        entries = []

        for db_id, row in zip(db_ids, rows):
            entry = self[db_id]

            if row is not None:
                entry._prime(*row)  # NOQA

            entries.append(entry)

        return entries

    @_check_types.do
    def insert(self, x: float | int, y: float | int, z: float | int) -> "PJTPoint3D":
        """
        Add a point row.

        A point is pure geometry: it carries no owner and no order. Which
        wires/bundles use it, and where in their routes, is stored in
        ``pjt_wire_paths``/``pjt_bundle_paths``, not here.

        :param x: X coordinate.
        :type x: float | int

        :param y: Y coordinate.
        :type y: float | int

        :param z: Z coordinate.
        :type z: float | int

        :returns: The new point row.
        :rtype: :class:`PJTPoint3D`
        """

        db_id = PJTTableBase.insert(self, x=float(x), y=float(y), z=float(z), parent_point_id=None)
        return PJTPoint3D(self, db_id)


@capturable()
class PJTPoint3D(PJTEntryBase):
    """
    One row of ``pjt_points3d``, with a reactive geometry Point.

    **NORMAL LIFECYCLE**

    ``PJTPoint3D`` is a singleton keyed by ``db_id`` via
    ``_PJTEntrySingleton``. The first call to ``.point`` creates a
    :class:`~harness_designer.geometry.point.Point` singleton (keyed on
    ``db_id + b'3d'`` via ``PointMeta``) and binds ``_update_point`` as a
    callback. From that moment on, every coordinate mutation on the geometry
    Point automatically writes ``x / y / z`` back to the database row -- no
    explicit save call is ever needed::

        pjt = project.points3d[row_id]
        pjt.point.x = 10.0   # fires _update_point -> UPDATE pjt_points3d

    **ATTACH / CLONE LIFECYCLE (the voodoo part)**

    The wire handler creates a *preview* ``PJTPoint3D`` row (its own row id,
    call it ``preview_id``) so the user can drag a stop position before
    committing. When the user drops the wire onto an existing terminal, the
    preview geometry Point must be merged with the terminal's real Point (row id
    ``real_id``). That merge is done via
    :meth:`~harness_designer.geometry.point.Point.attach`::

        terminal_point.attach(pjt_preview.point)

    From that moment ``pjt_preview.point.db_id`` returns ``real_id + b'3d'`` --
    the root's id -- because all ``db_id`` lookups on a delegating Point forward
    to the root. ``pjt_preview._db_id`` is still ``preview_id`` at this point.

    **SELF-HEALING VIA _update_point**

    The very next time the root moves (or any coordinate change propagates
    through the delegation chain), ``_update_point`` fires on the preview
    instance. At that point it compares::

        db_id = point.db_id[:-2]        # -> real_id  (root's row id)
        if db_id != self._db_id:        # real_id != preview_id  -> mismatch

    The mismatch branch runs exactly once:

    1. ``point.unbind(self._update_point)`` -- removes this callback from the
       shared root's callback list so it never fires again.
    2. ``self._stored_point3d = None`` -- invalidates the cached geometry Point.
    3. ``self._db_id = db_id`` -- updates this instance's row id to ``real_id``.
    4. ``self._is_clone = True`` -- marks this instance permanently as a clone.

    The cached ``x``/``y``/``z`` are dropped at the same time.

    After this, ``pjt_preview`` is effectively an alias for ``real_id``. Any code
    that still holds a reference to ``pjt_preview`` (e.g. a wire's cached
    endpoint entry) will now get the real shared Point on the next ``.point``
    access, because ``self.db_id + b'3d'`` resolves to ``real_id + b'3d'`` and
    ``PointMeta`` returns the live root instance.

    **CLONE GUARD IN .point**

    The ``.point`` property checks ``_is_clone`` before binding
    ``_update_point``::

        if not self._is_clone:
            self._stored_point3d.bind(self._update_point)

    This prevents a second DB-write callback from being registered on the real
    shared Point -- the ``real_id`` ``PJTPoint3D`` already has its own
    ``_update_point`` bound and is the sole writer for that row.

    **SINGLETON CACHE CLEANUP**

    After the self-heal, ``_PJTEntrySingleton._instances`` still holds a stale
    entry ``preview_id`` -> ``weakref(pjt_preview)``. This is harmless:
    ``pjt_preview`` now reports ``db_id=real_id`` and ``_is_clone=True``, so
    everything it exposes is correct. When the preview DB row is eventually
    deleted and the last Python reference to ``pjt_preview`` is dropped, the
    garbage collector collects the instance and the weakref finalizer registered
    by ``_PJTEntrySingleton.__call__`` removes the stale cache entry
    automatically. No manual cache surgery is required.
    """

    _table: PJTPoints3DTable = None

    @property
    @_check_types.do
    def table(self) -> PJTPoints3DTable:
        """
        Return the table this row belongs to.

        :returns: The owning table.
        :rtype: :class:`PJTPoints3DTable`
        """

        return self._table

    _stored_x: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def x(self) -> float:
        """
        Return the X coordinate, read from the database once and then cached.

        :returns: The X coordinate.
        :rtype: float
        """

        if self._stored_x is DefaultStoredValue:
            self._stored_x = self._table.select('x', id=self._db_id)[0][0]

        return self._stored_x

    @x.setter
    @_check_types.do
    def x(self, value: float) -> None:
        """
        Cache and store the X coordinate.

        :param value: The new X coordinate.
        :type value: float
        """

        self._stored_x = value
        self._table.update(self._db_id, x=value)

    _stored_y: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def y(self) -> float:
        """
        Return the Y coordinate, read from the database once and then cached.

        :returns: The Y coordinate.
        :rtype: float
        """

        if self._stored_y is DefaultStoredValue:
            self._stored_y = self._table.select('y', id=self._db_id)[0][0]

        return self._stored_y

    @y.setter
    @_check_types.do
    def y(self, value: float) -> None:
        """
        Cache and store the Y coordinate.

        :param value: The new Y coordinate.
        :type value: float
        """

        self._stored_y = value
        self._table.update(self._db_id, y=value)

    _stored_z: float | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def z(self) -> float:
        """
        Return the Z coordinate, read from the database once and then cached.

        :returns: The Z coordinate.
        :rtype: float
        """

        if self._stored_z is DefaultStoredValue:
            self._stored_z = self._table.select('z', id=self._db_id)[0][0]

        return self._stored_z

    @z.setter
    @_check_types.do
    def z(self, value: float) -> None:
        """
        Cache and store the Z coordinate.

        :param value: The new Z coordinate.
        :type value: float
        """

        self._stored_z = value
        self._table.update(self._db_id, z=value)

    @_check_types.do
    def _prime(self, x: float, y: float, z: float, parent_point_id: bytes | None) -> None:
        """
        Give the row the values read for it, unless it already holds its own.

        :param x: The X coordinate.
        :type x: float

        :param y: The Y coordinate.
        :type y: float

        :param z: The Z coordinate.
        :type z: float

        :param parent_point_id: The parent point's row id, or ``None``.
        :type parent_point_id: bytes | None
        """

        if self._stored_x is DefaultStoredValue:
            self._stored_x = x

        if self._stored_y is DefaultStoredValue:
            self._stored_y = y

        if self._stored_z is DefaultStoredValue:
            self._stored_z = z

        if self._stored_parent_point_id is DefaultStoredValue:
            self._stored_parent_point_id = parent_point_id

    @_check_types.do
    def _update_point(self, point: _point.Point) -> None:
        """
        Write a moved point's coordinates back to this row.

        Bound as the callback of the point returned by :attr:`point`. When the
        point's ``db_id`` no longer names this row (the point was attached to another
        one), nothing is written: this instance unbinds itself and becomes an alias
        of that other row (see the class docstring).

        :param point: The point that changed.
        :type point: :class:`~harness_designer.geometry.point.Point`
        """

        db_id = point.db_id[:-2]
        if db_id != self._db_id:
            point.unbind(self._update_point)
            self._stored_point3d = None
            self._db_id = db_id
            self._is_clone = True
            self._stored_x = DefaultStoredValue
            self._stored_y = DefaultStoredValue
            self._stored_z = DefaultStoredValue
            return
        # KNOWN POTENTIAL ISSUE (2026-09-06): this early return skips
        # refreshing _stored_x/_stored_y/_stored_z (below), not just the
        # redundant self._table.update() call. PJTPoint3D is a singleton
        # keyed by db_id (see the class docstring), so if anything has
        # ever read .x/.y/.z directly on this same row (warming the
        # cache) before a housing move/rotate batch-writes through here
        # again, this row's cached x/y/z go stale relative to the real
        # DB row and the live .point Point (which stays correct -- the
        # batch cascade mutates it directly) -- a real bug class,
        # confirmed present, that could bite anywhere something reads
        # .x/.y/.z directly instead of through .point.
        #
        # Tried moving the cache refresh above this check (so only the
        # DB write is skipped) -- that fix broke cavity selection
        # immediately after a fresh housing placement (a pre-existing,
        # already-worked-around construction-ordering issue, see
        # MEMORY.md's "Confirmed bug (2026-07-25)" entry), so it was
        # reverted. The actual 2-5mm cavity/terminal offset this was
        # originally chasing turned out to be unrelated (see
        # objects/objects_3d/base_3d.py's floor-lock comments and
        # objects/objects_pegboard/cavity.py's peg-board seeding fix).
        # Left as-is for now -- don't "fix" this again without also
        # working out why it breaks fresh-housing cavity selection.
        x, y, z = point.as_float
        self._stored_x = x
        self._stored_y = y
        self._stored_z = z
        self._table.update(self._db_id, x=x, y=y, z=z)

    _stored_parent_point_id: bytes | None | DefaultStoredValueType = DefaultStoredValue

    @property
    @dump_property(severity=2)
    @_check_types.do
    def parent_point_id(self) -> bytes | None:
        """
        Return the id of the point this one was cloned from.

        ``None`` for a canonical point (or any point that was never cloned at all).

        Set by ``objects.terminal.Terminal._own_or_cloned_point_id`` when a
        second-or-later wire attaching to the same terminal/cavity needs its own
        waypoint row (historically a point row's own ``wire_id``/``idx`` tag could
        only belong to one wire, so it could not literally share the canonical row;
        wires' routes are now ``pjt_wire_paths`` rows and CAN share a point, so the
        clone is no longer strictly required -- kept as is until reworked). This is
        how the clone still tracks that canonical point's own movement instead of
        being left behind: see
        ``pjt_housing.PJTHousing._update_position3d``/``_update_angle3d``, which look
        up every clone of a terminal's/cavity's own wire-side points by this column
        and move them along with their parent in the same batch.

        :returns: The referenced ``pjt_points3d`` row id, or ``None``.
        :rtype: bytes | None
        """

        if self._stored_parent_point_id is DefaultStoredValue:
            self._stored_parent_point_id = self._table.select(
                'parent_point_id', id=self._db_id)[0][0]

        return self._stored_parent_point_id

    @parent_point_id.setter
    @_check_types.do
    def parent_point_id(self, value: bytes | None) -> None:
        """
        Cache and store the parent point id.

        Only the column is written; the follow callback is not bound or unbound here
        (see :meth:`attach_to_parent` and :meth:`detach_from_parent`).

        :param value: The parent ``pjt_points3d`` row id, or ``None``.
        :type value: bytes | None
        """

        self._stored_parent_point_id = value
        self._table.update(self._db_id, parent_point_id=value)

    _stored_point3d: _point.Point = None
    _is_clone: bool = False

    @property
    @_check_types.do
    def point(self) -> _point.Point:
        """
        Return the live point for this row.

        Built on first access and cached. A row bound to a housing slot gets a point
        over its pool row; any other row gets a normal point (see "POOLED 3D
        STORAGE", section 7, of the module docstring of ``pjt_housing``). The point's
        ``db_id`` is the row id followed by ``b'3d'``.

        Unless this instance is a clone, :meth:`_update_point` is bound to the point.
        When the row has a ``parent_point_id``, :meth:`_sync_from_parent` is also
        bound to the parent's point.

        :returns: The shared point of this row.
        :rtype: :class:`~harness_designer.geometry.point.Point`
        """

        if self._stored_point3d is None:
            # A row bound to a housing slot gets a Point over its pool row; any other row gets a
            # normal Point (module docstring of pjt_housing.py, "POOLED 3D STORAGE", section 7).
            point = self._table.db.slot_pools3d.build_point(self._db_id, self.db_id + b'3d')

            if point is None:
                point = _point.Point(self.x, self.y, self.z, db_id=self.db_id + b'3d')

            self._stored_point3d = point
            if not self._is_clone:
                self._stored_point3d.bind(self._update_point)

            # Child-point tracking (see parent_point_id/_sync_from_parent) --
            # distinct from the _is_clone/.attach() alias mechanism above:
            # this row is a real, independently-written row (used by its
            # own wire's route, e.g. a second/third/fourth wire
            # attached to the same terminal -- see objects.terminal.
            # Terminal._own_or_cloned_point_id), not a dead alias forwarding
            # entirely to another row. It keeps its own _update_point
            # binding (so it still persists its own x/y/z when moved
            # directly); it just also follows its parent's own position
            # whenever THAT moves outside of a housing move/rotate, via a
            # second, one-directional binding on the parent's own Point.
            #
            # Deliberately NOT relied on for a whole-housing move/rotate --
            # PJTHousing._update_position3d/_update_angle3d instead collect
            # every child directly (_find_child_points) and fold them into
            # the same single vectorized numpy delta + one batch_update
            # call everything else in that cascade already goes through,
            # to avoid one individual UPDATE per child point on every drag
            # frame when a housing has many terminals/wires. This binding
            # covers every OTHER way a parent point can move instead (a
            # terminal repositioned within its cavity, wherever in the code
            # that happens) -- confirmed acceptable to leave both active
            # simultaneously (a housing move may redundantly re-fire this
            # for children it already just batch-moved, a harmless no-op
            # delta) since a parent realistically only ever has a handful
            # of children (e.g. 3-4 ground wires tied into one ring
            # terminal), never housing-cascade-scale numbers.
            parent_id = self.parent_point_id
            if parent_id is not None:
                parent_point = self._table.db.pjt_points3d_table[parent_id].point
                parent_point.bind(self._sync_from_parent)

        return self._stored_point3d

    @_check_types.do
    def _sync_from_parent(self, parent_point: _point.Point) -> None:
        """
        Follow a movement of the parent point.

        Bound (see :attr:`point`) on the canonical point this row was created as a
        child of (``parent_point_id``). The child moves onto the parent: applying the
        delta via ``+=`` (rather than assigning x/y/z directly) fires this row's own
        already-bound ``_update_point`` the exact same way any other direct move
        would, so it persists to this row's own database entry normally -- no
        special-cased write path is needed here.

        :param parent_point: The parent's point.
        :type parent_point: :class:`~harness_designer.geometry.point.Point`
        """

        delta = parent_point - self._stored_point3d
        self._stored_point3d += delta

    @_check_types.do
    def detach_from_parent(self) -> None:
        """
        Stop following the parent point and become a point of its own.

        The point stays where it is now. Does nothing for a point that has no parent.
        Used when a cable's conductor leaves the cable's end (the conductor's end
        point was a child of the cable's end until then).
        """

        parent_id = self.parent_point_id

        if parent_id is None:
            return

        if self._stored_point3d is not None:
            parent_point = self._table.db.pjt_points3d_table[parent_id].point
            parent_point.unbind(self._sync_from_parent)

        self.parent_point_id = None

    @_check_types.do
    def attach_to_parent(self, parent_id: bytes) -> None:
        """
        Become a child of another point: move onto it and follow it from now on.

        The reverse of :meth:`detach_from_parent`. A point that already has a parent
        is detached from it first.

        :param parent_id: The ``pjt_points3d`` row to follow.
        :type parent_id: bytes
        """

        if self.parent_point_id is not None:
            self.detach_from_parent()

        self.parent_point_id = parent_id

        was_live = self._stored_point3d is not None
        self.point  # NOQA (a point made live now binds the follow callback itself, as it is made with a parent)
        parent_point = self._table.db.pjt_points3d_table[parent_id].point

        if was_live:
            parent_point.bind(self._sync_from_parent)

        self._sync_from_parent(parent_point)

    @_check_types.do
    def is_referenced(self) -> bool:
        """
        Return whether anything still references this point row.

        Checked by :meth:`delete` before actually removing the row.

        **Phased rollout (see TODO.md's "Safe point-deletion / ownership design
        spec" entry) -- wired in so far:**

        * Phase 1 (2026-09-02): ``pjt_notes``.
        * Phase 2 (2026-09-02): ``pjt_boots``/``pjt_covers``/``pjt_cpa_locks``/
          ``pjt_tpa_locks`` (each accessory's own ``point3d_id``/``scale3d_id``) and
          ``pjt_housings``' own ``boot_point3d_id``/``cover_point3d_id``/
          ``cpa_lock_point3d_id``/``tpa_lock_1_point3d_id``/
          ``tpa_lock_2_point3d_id`` -- the accessory's ``point3d_id`` and the owning
          housing's own column are always the SAME shared point id (the housing owns
          it, the accessory reuses it directly, never a clone), so in practice either
          check alone would already catch it; both are checked anyway for
          defensiveness/completeness rather than relying on that invariant never
          being violated.
        * Phase 3 (2026-09-02): ``pjt_seals`` (its own ``point3d_id``/
          ``scale3d_id``) and both possible owners' own columns --
          ``pjt_housings.seal_point3d_id`` (a housing-level MAT seal) and
          ``pjt_terminals.seal_point3d_id`` (a terminal-seated SWS/single-wire-seal)
          -- same shared-id reasoning as Phase 2.
        * Phase 5 (2026-09-02): the hub tables' own remaining point columns --
          ``pjt_housings.point3d_id`` (its own identity anchor, never shared with
          anything else); ``pjt_cavities``' own ``point3d_id`` (identity anchor),
          ``terminal_point3d_id`` (shared with ``pjt_terminals.point3d_id`` -- a
          cavity's own pre-visualization guess at where a terminal will sit, before
          one is actually seated) and ``wire_point3d_id`` (the cavity's wire-exit
          routing point, reused as an interior waypoint on any wire routed through it
          -- see ``Terminal.add_wire``; the wire side of this sharing is not wired in
          here until Phase 6); ``pjt_terminals``' own ``point3d_id`` (identity
          anchor, shared with ``pjt_cavities.terminal_point3d_id``),
          ``wire_point3d_id`` (the terminal's own back-routing point, same
          interior-waypoint reuse as the cavity's), and ``attach_point3d_id`` (the
          crimp point, reused directly as a wire's own start/stop -- the wire side is
          not wired in until Phase 6 either).
        * Phase 6 (2026-09-02): ``pjt_wires``/``pjt_bundles`` -- both their own
          start/stop endpoints (forward references, named directly by
          ``start_point3d_id``/``stop_point3d_id``) AND the backward, count-unknown
          case that started this whole design spec -- a point's own
          ``wire_id``/``bundle_id`` tag, checked for whether that wire/bundle still
          actually EXISTS (not just whether the tag is set -- a stale tag must not
          read as "referenced").
        * Phase 7 (2026-09-02): ``pjt_transitions`` (its own identity anchor
          ``point3d_id``) and ``pjt_transition_branches`` (its own ``point3d_id`` --
          a branch's own row is itself the same backward, count-unknown shape against
          its owning transition that Phase 6 covers for wire/bundle waypoints, just
          via a whole row's ``transition_id`` instead of a point's own tag -- see
          ``PJTTransition.delete()``'s own docstring).
        * Phase 8 (2026-09-02): the remaining markers/multi-point objects --
          ``pjt_wire_layouts``/``pjt_bundle_layouts`` (own ``point3d_id``),
          ``pjt_wire_markers`` (own ``point3d_id``), ``pjt_splices`` (own
          ``start_point3d_id``/``stop_point3d_id``/``branch_point3d_id`` -- often the
          SAME id as a wire's own start/stop, already caught by Phase 6, checked
          again for defensiveness), and ``pjt_wire_service_loops`` (own
          ``start_point3d_id``/``stop_point3d_id``, an ordinary forward reference --
          no self-tagging column exists for service loops).

        The route rows (``pjt_wire_paths``, ``pjt_bundle_paths``,
        ``pjt_cable_paths``), the cables and the cable conductors are checked as
        well.

        Until every phase lands, this can still return ``False`` for a point that is
        actually in live use via a column this method does not know about yet -- do
        not treat a ``False`` result as a global guarantee of safety before the
        rollout is complete.

        :returns: ``True`` when some row still uses this point.
        :rtype: bool
        """

        db = self._table.db

        if db.pjt_notes_table.select(
            'id', OR=True, point3d_id=self.db_id, scale3d_id=self.db_id
        ):
            return True

        for table in (
            db.pjt_boots_table, db.pjt_covers_table,
            db.pjt_cpa_locks_table, db.pjt_tpa_locks_table,
            db.pjt_seals_table,
        ):
            if table.select('id', OR=True, point3d_id=self.db_id, scale3d_id=self.db_id):
                return True

        if db.pjt_housings_table.select(
            'id', OR=True,
            boot_point3d_id=self.db_id, cover_point3d_id=self.db_id,
            cpa_lock_point3d_id=self.db_id,
            tpa_lock_1_point3d_id=self.db_id, tpa_lock_2_point3d_id=self.db_id,
            seal_point3d_id=self.db_id, point3d_id=self.db_id,
        ):
            return True

        if db.pjt_cavities_table.select(
            'id', OR=True, point3d_id=self.db_id,
            terminal_point3d_id=self.db_id, wire_point3d_id=self.db_id,
        ):
            return True

        if db.pjt_terminals_table.select(
            'id', OR=True, seal_point3d_id=self.db_id, point3d_id=self.db_id,
            wire_point3d_id=self.db_id, attach_point3d_id=self.db_id,
        ):
            return True

        # Interior waypoints: a wire's or a bundle's own ordered waypoint
        # list is stored as rows in pjt_wire_paths/pjt_bundle_paths that
        # reference this point (any number of wires can share it), not as
        # owner tags on the point itself. A route row is deleted with its
        # wire/bundle (PJTWire.delete/PJTBundle.delete), so a row that
        # exists always means the point is still in use.
        if db.pjt_wire_paths_table.select('id', point3d_id=self.db_id):
            return True

        if db.pjt_bundle_paths_table.select('id', point3d_id=self.db_id):
            return True

        # A wire/bundle's own start/stop endpoint is a forward reference
        # (unlike its interior waypoints above) -- named directly by
        # start_point3d_id/stop_point3d_id, not self-tagged.
        if db.pjt_wires_table.select(
            'id', OR=True, start_point3d_id=self.db_id, stop_point3d_id=self.db_id
        ):
            return True

        if db.pjt_bundles_table.select(
            'id', OR=True, start_point3d_id=self.db_id, stop_point3d_id=self.db_id
        ):
            return True

        # A cable's own ends, its route (pjt_cable_paths), and its conductors' ends and the points where they leave the
        # cable's trunk (2026-11-05).
        if db.pjt_cable_paths_table.select('id', point3d_id=self.db_id):
            return True

        if db.pjt_cables_table.select(
            'id', OR=True, start_point3d_id=self.db_id, stop_point3d_id=self.db_id
        ):
            return True

        if db.pjt_cable_conductors_table.select(
            'id', OR=True, start_point3d_id=self.db_id, stop_point3d_id=self.db_id,
            start_split_point3d_id=self.db_id, stop_split_point3d_id=self.db_id
        ):
            return True

        # Phase 7 (2026-09-02): pjt_transitions' own identity anchor, and
        # pjt_transition_branches' own point (each branch is itself a
        # backward, count-unknown reference against its OWNING
        # transition -- transition_id, no fixed branch1_id..branch6_id
        # columns -- but its own point3d_id here is an ordinary forward
        # reference, same shape as everything else in this block).
        if db.pjt_transitions_table.select('id', point3d_id=self.db_id):
            return True

        if db.pjt_transition_branches_table.select('id', point3d_id=self.db_id):
            return True

        # Phase 8 (2026-09-02): markers and the remaining multi-point
        # objects. WireLayout/BundleLayout are pure markers (a bend/seam
        # already tagged as a waypoint elsewhere, or a snap-target) --
        # their own point3d_id is a forward reference, same as always.
        # WireMarker likewise (its own wire_id is a forward reference TO
        # a wire, not a point self-tag -- unlike Phase 6's wire_id on the
        # point itself). Splice's own start/stop/branch points are often
        # literally the SAME point id as some wire's own start/stop
        # (already caught by Phase 6's pjt_wires check), checked again
        # here for defensiveness/completeness, same as every other
        # shared-point pair in this design. Wire-service-loop start/stop
        # are ordinary forward references, no self-tagging shape at all
        # (no wire_service_loop_id column exists on the points tables).
        if db.pjt_wire_layouts_table.select('id', point3d_id=self.db_id):
            return True

        if db.pjt_bundle_layouts_table.select('id', point3d_id=self.db_id):
            return True

        if db.pjt_wire_markers_table.select('id', point3d_id=self.db_id):
            return True

        if db.pjt_splices_table.select(
            'id', OR=True, start_point3d_id=self.db_id,
            stop_point3d_id=self.db_id, branch_point3d_id=self.db_id,
        ):
            return True

        if db.pjt_wire_service_loops_table.select(
            'id', OR=True, start_point3d_id=self.db_id, stop_point3d_id=self.db_id
        ):
            return True

        return False

    @_check_types.do
    def delete(self) -> None:
        """
        Delete this point row, but only if nothing still needs it.

        A safety-checked override of ``PJTEntryBase.delete``, so nothing (including
        the many existing call sites that already delete a stale/placeholder point
        directly, e.g. after a hover/click moves a wire's growing point on to a fresh
        one) can silently pull a point out from under some other row's own stored
        reference to it.

        A no-op (not an exception) when still referenced -- a caller that creates and
        immediately discards a throwaway placeholder point already expects
        ``delete()`` to just work; a point that is still genuinely in use should not
        have been asked to delete itself at all (that is a caller-side bug
        elsewhere), and raising here would just crash on top of that instead of
        surfacing it usefully.

        Before the row is deleted, the housing slot it was bound to is freed.
        """

        if self.is_referenced():
            return

        # Free the slot this row was bound to (module docstring of pjt_housing.py, section 6).
        self._table.db.slot_pools3d.point_deleted(self._db_id)

        super().delete()
