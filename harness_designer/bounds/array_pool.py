# © 2025-2026 Kevin G. Schlosser

"""
Shared block/slot storage engine behind both
:class:`~.aabb.AABB`/:class:`~.obb.OBB`.

One instance of a manager holds every object's box for a single view
(the Schematic editor, the Peg Board editor, or the 3D view each get
their own -- see the two subclasses for which view uses which). Storage
is a list of fixed-size (``block_size`` rows, default 50) numpy blocks
rather than one array that grows -- a numpy array can only grow by
allocating a new buffer and copying the old data into it, which would
silently strand any previously-taken reference to the old buffer (numpy
itself refuses to grow an array *in place* while anything still
references it, precisely because of this hazard). A fixed-size block,
once allocated, never moves or resizes again for the rest of the
program -- growing just means appending another block, so an object's
own row is at a permanent address for its entire lifetime, and this
never needs to guard against or even detect a resize.

Three more lists are kept in lockstep with the block list, one entry
added per block:

- ``_refs`` -- a plain Python list of ``block_size`` weak references
  (or ``None``), addressed the same way as the bounds block itself, so
  a hit test's matching row can be resolved back to the real object
  that owns it (see :meth:`resolve`). A plain list, not a ``dict``
  keyed by slot -- the address space is already dense (every slot is
  exactly ``(block, index)``), so there's nothing a hash table buys
  over direct indexing here.
- ``_visible`` -- one boolean per slot, reset to ``False`` in a batch
  every time :meth:`reset_visible` is called (once per frame, at the
  start of a view's own render pass) and set back to ``True`` inline by
  whichever objects actually get drawn that frame (see
  :meth:`mark_visible`, called from inside an object's own ``render()``
  override). "Currently in view" falls out of this for free -- nothing
  here ever has to detect an object entering or leaving view itself,
  since that's already exactly what decides whether ``render()`` gets
  called on it at all.
- Slot reuse: :meth:`release` (called once, when the owning object is
  deleted -- and ONLY then) pushes the freed slot index onto a
  free-list, and the row itself gets overwritten with a sentinel value
  (supplied by the subclass) that can never satisfy a real geometric
  query -- so a matching hit test can never resolve to a slot that's
  actually been freed, without a separate "is this slot still alive"
  check anywhere.

A slot's own address never changes for its whole lifetime -- released
slots are only ever reused via the free-list at the SAME address,
nothing is ever renumbered/compacted -- so an object holding onto a
slot index never needs to be told anything moved.

:meth:`hit_test` is the entry point for a bulk ray-vs-everything query
(object picking) -- it filters down to the currently-visible rows via
:meth:`snapshot_visible`, then hands the surviving rows to the
subclass's own :meth:`_vectorized_ray_test` (AABB slab test or OBB
slab-on-local-axes test -- see :mod:`~.aabb`/:mod:`~.obb`), and maps
the result back to real slot indices a caller can :meth:`resolve` into
the objects that actually got hit.
"""

from typing import TYPE_CHECKING, Union as _Union

import threading
import weakref
import numpy as np

from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..objects.objectsvar import base_var as _base_var


# Slot categories for :meth:`ArrayPool.set_tag`. Add new ones here.
TAG_NONE = 0

# schematic housing/splice/note -- a hard obstacle for wire routing
TAG_OBSTACLE = 1


class ArrayPool:
    """
    Block and slot storage of one bounding box per object.

    See the module docstring for the overall design. Not used directly:
    :class:`~harness_designer.bounds.aabb.AABB` and
    :class:`~harness_designer.bounds.obb.OBB` supply the row shape and sentinel
    row for their own box type, plus the actual ray test math through
    :meth:`_vectorized_ray_test`.
    """

    @_check_types.do
    def __init__(self, sentinel_row: list, block_size: int = 50,
                 dtype: type = np.float32):
        """
        Create an empty pool.

        The default float32 dtype is load-bearing: rows are handed straight to
        ``gl/culling/culling.pyx``, which declares them ``float[::1]``.
        A float64 row raises a buffer dtype mismatch there and every frame's
        cull fails (nothing but non-culled gizmos draws).

        :param sentinel_row: Value of an unused row; its shape is the shape
                             of every row of the pool.
        :type sentinel_row:  list

        :param block_size: Number of rows per block.
        :type block_size:  int

        :param dtype: Element type of the blocks.
        :type dtype:  type
        """

        self._block_size = block_size

        # float32 is load-bearing: rows are handed straight to
        # gl/culling/culling.pyx, which declares them ``float[::1]`` --
        # a float64 row raises a buffer dtype mismatch there and every
        # frame's cull fails (nothing but non-culled gizmos draws).
        self._dtype = dtype
        self._sentinel_row = np.asarray(sentinel_row, dtype=dtype)

        self._shape = (self._block_size,) + self._sentinel_row.shape

        self._blocks: list[np.ndarray] = []
        self._refs = []
        self._visible_refs = []
        self._visible = np.empty((0,), dtype=bool)

        self._tags = np.empty((0,), dtype=np.uint8)
        self._free: list[int] = []
        self._issued_in_last_block = 0

        # loader threads claim slots side by side
        self._lock = threading.RLock()

    @_check_types.do
    def reset(self) -> None:
        """
        Drop every block and slot, back to the empty state, in place.

        The pool object itself stays the same, so every object and canvas
        already holding a reference to it keeps a valid one. This is for
        unloading a project: its objects are never individually deleted (see
        ``MainFrame.unload``, the caller), so their slots would otherwise stay
        behind forever.

        Storage is dropped, not wiped: a torn down object's ``_aabb`` / ``_obb``
        row view keeps pointing at its own old array, so a stray late write from
        it can't land in a slot a new object now owns.

        Every slot index handed out before the reset is meaningless afterwards.
        Delete anything that owns a slot you still want (e.g. the 3D focal
        target, see ``Canvas.delete_focal_target``) *before* calling this, and
        recreate it afterwards.
        """

        self._blocks: list[np.ndarray] = []
        self._refs = []
        self._visible_refs = []
        self._visible = np.empty((0,), dtype=bool)

        # One small integer per slot, in the same row order as
        # ``_visible`` -- see :meth:`set_tag`/:meth:`rows_tagged`.
        # ``TAG_NONE`` (0) for every unissued/released/untagged slot.
        self._tags = np.empty((0,), dtype=np.uint8)
        self._free: list[int] = []
        self._issued_in_last_block = 0

    @property
    @_check_types.do
    def block_size(self) -> int:
        """
        Number of rows in one block.

        :returns: The block size.
        :rtype: int
        """

        return self._block_size

    @_check_types.do
    def _add_block(self) -> None:
        """
        Append a new block filled with the sentinel row.

        Every row starts "released" until :meth:`allocate` hands it out,
        so a never issued row already reads as inert with no extra bookkeeping.
        """

        block = np.ascontiguousarray(
            np.array([self._sentinel_row] * self._block_size,
                     dtype=self._dtype))

        self._blocks.append(block)
        self._refs.extend([None] * self._block_size)

        self._visible = np.concatenate(
            (self._visible, np.zeros(self._block_size, dtype=bool)),
            axis=0, dtype=bool)

        self._tags = np.concatenate(
            (self._tags, np.zeros(self._block_size, dtype=np.uint8)),
            axis=0, dtype=np.uint8)

        self._issued_in_last_block = 0

    @_check_types.do
    def allocate(self, obj: "_base_var.BaseVar") -> int:
        """
        Claim a row for an object.

        A slot freed by an earlier release is reused at its own original address
        if there is one, otherwise the next never issued row of the last block
        is taken (appending a new block first if that block is full). The object
        is stored as a weak reference only (see :meth:`resolve`), the pool never
        keeps it alive just because it still holds a slot.

        :param obj: The object that will own the slot.
        :type obj:  :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :returns: The slot index, the object's handle for every other method
                  here for as long as it lives.
        :rtype: int
        """

        with self._lock:
            if self._free:
                index = self._free.pop()
            else:
                if (
                    not self._blocks or
                    self._issued_in_last_block >= self._block_size
                ):
                    self._add_block()

                index = (((len(self._blocks) - 1) * self._block_size) +
                         self._issued_in_last_block)

                self._issued_in_last_block += 1

            self._refs[index] = weakref.ref(obj)
            return index

    @_check_types.do
    def release(self, index: int) -> None:
        """
        Free a slot.

        Call exactly once, when the object that allocated it is deleted, never
        on a mere visibility or state change. The row is overwritten with the
        sentinel value, its weak reference cleared and the slot returned to the
        free list for :meth:`allocate` to reuse at the same address. Releasing
        a free slot does nothing.

        :param index: The slot index.
        :type index:  int
        """

        with self._lock:
            if self._refs[index] is None:
                # Already released (or never issued) -- a second call would
                # push the same slot onto the free-list twice and hand it to
                # two different objects.
                return

            block, slot = divmod(index, self._block_size)
            self._blocks[block][slot][:] = self._sentinel_row

            if self._visible[index]:
                self._visible_refs.pop(
                    self._visible_refs.index(self._refs[index]))

            self._refs[index] = None
            self._visible[index] = False
            self._tags[index] = TAG_NONE
            self._free.append(index)

    @_check_types.do
    def update(self, index: int, values: np.ndarray) -> None:
        """
        Overwrite a slot's row in place.

        :param index: The slot index.
        :type index:  int

        :param values: New row, in the shape and units of the subclass's row.
        :type values:  :class:`numpy.ndarray`
        """

        block, slot = divmod(index, self._block_size)
        self._blocks[block][slot][:] = values

    @_check_types.do
    def __contains__(self, item: "_base_var.BaseVar") -> bool:
        """
        Whether an object currently holds a slot.

        :param item: The object to look for.
        :type item:  :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :returns: True if the object has a slot.
        :rtype: bool
        """

        ref = weakref.ref(item)

        return ref in self._refs

    @_check_types.do
    def __getitem__(self, item: "_base_var.BaseVar") -> int:
        """
        Return the object's slot index, allocating one if it has none.

        This is what keeps one object from being given two boxes.

        :param item: The object whose slot is wanted.
        :type item:  :class:`~harness_designer.objects.objectsvar.base_var.BaseVar`

        :returns: The slot index.
        :rtype: int
        """

        # this next bit of code makes sure we are not double allocating
        # an aabb or obb for any object.
        ref = weakref.ref(item)

        if ref in self._refs:
            return self._refs.index(ref)

        return self.allocate(item)

    @_check_types.do
    def __setitem__(self, key: int, value: bool) -> None:
        """
        Mark a slot visible with ``pool[index] = True``.

        Any value other than True is ignored.

        :param key: The slot index.
        :type key:  int

        :param value: True to mark the slot visible.
        :type value:  bool
        """

        if value is True:
            self.mark_visible(key)

    @_check_types.do
    def set_tag(self, index: int, tag: int) -> None:
        """
        Put a slot in a category.

        A bulk query can then select the whole category at once with
        :meth:`rows_tagged` instead of walking objects in Python.

        :param index: The slot index.
        :type index:  int

        :param tag: One of the ``TAG_*`` constants.
        :type tag:  int
        """

        with self._lock:
            self._tags[index] = tag

    @_check_types.do
    def rows_tagged(self, tag: int,
                    exclude: list[int] | None = None) -> np.ndarray:
        """
        Return the rows of every slot with a given tag.

        The result is a copy, not a view. Visibility does not matter: a routing
        obstacle scan needs every such object, in view or not.

        :param tag: One of the ``TAG_*`` constants.
        :type tag:  int

        :param exclude: Slot indices to leave out even if tagged.
        :type exclude:  list[int] | None

        :returns: The matching rows as one new array.
        :rtype: :class:`numpy.ndarray`
        """

        mask = self._tags == tag

        if exclude:
            for index in exclude:
                mask[index] = False

        return self.snapshot()[mask]

    @_check_types.do
    def read(self, index: int) -> np.ndarray:
        """
        Return a slot's current row.

        The row is a view into the pool's block, not a copy.

        :param index: The slot index.
        :type index:  int

        :returns: The row.
        :rtype: :class:`numpy.ndarray`
        """

        block, slot = divmod(index, self._block_size)

        return self._blocks[block][slot]

    @_check_types.do
    def is_visible(self, index: int) -> bool:
        """
        Whether a slot's object was drawn in this view's current pass.

        The flag is set by :meth:`mark_visible` and cleared by
        :meth:`reset_visible`.

        :param index: The slot index.
        :type index:  int

        :returns: The visible flag.
        :rtype: bool
        """

        return bool(self._visible[index])

    @_check_types.do
    def mark_visible(self, index: int) -> None:
        """
        Flag a slot as drawn in the current frame.

        Called from inside the owning object's own ``render()``, see the module
        docstring's ``_visible`` bullet. Does nothing for a released slot
        (a deleted object still mid-render).

        :param index: The slot index.
        :type index:  int
        """

        if self._refs[index] is None:
            return

        self._visible[index] = True
        self._visible_refs.append(self._refs[index])

    @_check_types.do
    def reset_visible(self) -> None:
        """
        Clear every visible flag.

        Called once at the start of the view's render pass, before any object's
        ``render()`` runs this frame.
        """

        self._visible[:] = False
        del self._visible_refs[:]

    @_check_types.do
    def resolve(self, index: int) -> _Union["_base_var.BaseVar", None]:
        """
        Return the object a slot belongs to.

        A dead weak reference is not an error: this is a defensive guard,
        it should not normally happen if every object calls :meth:`release`
        on its deletion.

        :param index: The slot index.
        :type index:  int

        :returns: The live object, or None for a free slot or a collected object.
        :rtype: :class:`~harness_designer.objects.objectsvar.base_var.BaseVar` | None
        """

        ref = self._refs[index]

        return None if ref is None else ref()

    @_check_types.do
    def slot_at_row(self, index: int) -> tuple[int, int]:
        """
        Translate a :meth:`snapshot` row index into its block and position.

        Snapshot rows are a straight concatenation of every block in order.
        This is only needed when turning a bulk query's result back into real
        slots, everywhere else a slot is passed around as an opaque index.

        :param index: Row index of a snapshot.
        :type index:  int

        :returns: ``(block, slot)``.
        :rtype: tuple[int, int]
        """

        block, slot = divmod(index, self._block_size)

        return block, slot

    @_check_types.do
    def snapshot(self) -> np.ndarray:
        """
        Concatenate every row of every block into one array.

        This is for bulk vectorized queries (a hit test, a routing obstacle scan);
        released rows are included, but their sentinel value already keeps them
        from affecting a result. Row ``i`` of the result is :meth:`slot_at_row`'s
        ``i``.

        :returns: A new array with all rows.
        :rtype: :class:`numpy.ndarray`
        """

        if not self._blocks:
            return np.empty((0,) + self._shape[1:], dtype=self._dtype)

        return np.concatenate(self._blocks, axis=0)

    @_check_types.do
    def snapshot_live(self) -> np.ndarray:
        """
        Like :meth:`snapshot`, but only the rows whose slot is issued.

        For whole-pool aggregates (e.g.
        :meth:`~harness_designer.bounds.aabb.AABB.extent`), where a sentinel
        row would skew the answer. "Issued" means the slot has not been released,
        *not* that its object is still alive: a project's objects are torn down
        without being deleted, so their rows are still exactly what the project
        occupied, which is what a caller reading the bounds after teardown wants.

        :returns: The rows of issued slots.
        :rtype: :class:`numpy.ndarray`
        """

        rows = self.snapshot()
        if not rows.shape[0]:
            return rows

        issued = np.fromiter(
            (ref is not None for ref in self._refs),
            dtype=bool, count=len(self._refs))

        return rows[issued]

    @_check_types.do
    def visible_objects(self) -> list["_base_var.BaseVar"]:
        """
        Return the objects marked visible since the last :meth:`reset_visible`.

        An object marked more than once is listed more than once.

        :returns: The live objects, in the order they were marked.
        :rtype: list[:class:`~harness_designer.objects.objectsvar.base_var.BaseVar`]
        """

        ret = []
        for ref in self._visible_refs:
            if ref is None:
                continue

            obj = ref()
            if obj is None:
                continue

            ret.append(obj)

        return ret

    @_check_types.do
    def snapshot_visible(self) -> np.ndarray:
        """
        Return the visible flags in the row order of :meth:`snapshot`.

        AND the two together to restrict a bulk query to what is in
        view this frame.

        :returns: A copy of the boolean flags.
        :rtype: :class:`numpy.ndarray`
        """

        if not self._blocks:
            return np.empty((0,), dtype=bool)

        return self._visible.copy()

    @_check_types.do
    def _vectorized_ray_test(
        self,
        rows: np.ndarray,
        origin: np.ndarray,
        direc: np.ndarray,
        t0: float,
        t1: float
    ) -> tuple[np.ndarray, np.ndarray]:

        """
        Subclass hook: test a ray against many rows at once.

        :class:`~harness_designer.bounds.aabb.AABB` implements this as a slab
        test against each row's min and max corners,
        :class:`~harness_designer.bounds.obb.OBB` as a slab test against each
        row's oriented edge axes, mirroring ``gl.object_picker._ray_intersect_aabb``
        and ``_ray_intersect_obb``.

        :param rows: ``(N, ...)`` array in this pool's row shape.
        :type rows:  :class:`numpy.ndarray`

        :param origin: Ray origin in world space.
        :type origin:  :class:`numpy.ndarray`

        :param direc: Normalized ray direction in world space.
        :type direc:  :class:`numpy.ndarray`

        :param t0: Minimum accepted distance along the ray.
        :type t0:  float

        :param t1: Maximum accepted distance along the ray.
        :type t1:  float

        :returns: ``(hit_mask, t_vals)``, both of shape ``(N,)``: the hits as a
                  bool array and the ray entry distance of every row (garbage
                  where *hit_mask* is False).
        :rtype: tuple[:class:`numpy.ndarray`, :class:`numpy.ndarray`]

        :raises NotImplementedError: Always, subclasses must override.
        """

        raise NotImplementedError

    @_check_types.do
    def hit_test(self, origin: np.ndarray, direc: np.ndarray,
                 t0: float = 0.0, t1: float = np.inf,
                 visible_only: bool = True) -> list[tuple[int, float]]:

        """
        Test a ray against the stored rows.

        With *visible_only* (the normal case, there is no reason to ray test an
        object that isn't even being drawn this frame) only rows flagged visible
        are tested.

        :param origin: Ray origin in world space, shape ``(3,)``.
        :type origin:  :class:`numpy.ndarray`

        :param direc: Ray direction in world space, shape ``(3,)``, expected
                      to be normalized (the convention of
                      ``gl.object_picker.find_object``).
        :type direc:  :class:`numpy.ndarray`

        :param t0: Minimum accepted hit distance along the ray.
        :type t0:  float

        :param t1: Maximum accepted hit distance along the ray.
        :type t1:  float

        :param visible_only: Restrict the test to rows flagged visible this frame
                             (see :meth:`mark_visible` / :meth:`reset_visible`).
                             False tests every row regardless of visibility.
        :type visible_only:  bool

        :returns: ``(index, t_hit)`` pairs, nearest first. *index* is the pool's own
                  slot index, the value :meth:`allocate` and :meth:`__getitem__`
                  hand out, so the object is ``pool.resolve(index)``.
        :rtype: list[tuple[int, float]]
        """

        rows = self.snapshot()
        if rows.shape[0] == 0:
            return []

        if visible_only:
            visible = self.snapshot_visible()
        else:
            visible = np.ones(rows.shape[0], dtype=bool)

        candidate_indices = np.nonzero(visible)[0]
        if candidate_indices.size == 0:
            return []

        candidate_rows = rows[candidate_indices]

        hit_mask, t_vals = self._vectorized_ray_test(
            candidate_rows, origin, direc, t0, t1)

        hit_local = np.nonzero(hit_mask)[0]
        if hit_local.size == 0:
            return []

        results = [(int(candidate_indices[i]), float(t_vals[i]))
                   for i in hit_local]

        results.sort(key=lambda pair: pair[1])

        return results
