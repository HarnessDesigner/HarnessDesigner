# (c) 2025-2026 Kevin G. Schlosser

"""The GPU side of the pooled arenas, and the idle-time maintenance both pools share.

``arena_pool.py`` is the GL-free bookkeeping and the planner. This module adds:

* :class:`BufferArena`: an :class:`arena_pool.ArenaMap` with a GL buffer. It can move a model to another arena, rebuild itself
  packed down, and be trimmed, all by GPU-to-GPU copies. A subclass says how many bytes a slot is (``STRIDE_BYTES``).
* :class:`ArenaPoolBase`: the mechanics of a pool of such arenas, the same for every pool (the model meshes of ``vbo.py``, the
  wire path rows of ``wire_pool.py``): one ``app.CallLater`` for a burst of changes, guarded by a flag that is set when
  ``CallLater`` is called and cleared when the pass is done; the pass runs under the owner's GL context, plans with
  :func:`arena_pool.plan` and replays the steps on the real buffers. A pool fills in the hooks.
"""

from typing import TYPE_CHECKING

import threading
import weakref
from OpenGL import GL
from PySide6 import QtCore

from .. import logger as _logger
from .. import check_types as _check_types
from . import arena_pool as _arena_pool
from . import vbo_lock as _vbo_lock
from ..thread_ident import MAIN_THREAD_ID

if TYPE_CHECKING:
    from ..ui import mainframe as _mainframe


class BufferArena(_arena_pool.ArenaMap):
    """
    One GPU buffer that fixed-size slots are sub-allocated from.

    A slot is whatever the subclass says it is (a vertex of a mesh, a row of a wire
    path); ``capacity_vertices`` and the other sizes of
    :class:`~harness_designer.gl.arena_pool.ArenaMap` count slots. A subclass sets
    ``STRIDE_BYTES``, the number of bytes in a slot. Every method that touches the
    buffer needs a current GL context.
    """

    # bytes per slot; a subclass sets it
    STRIDE_BYTES: int = 0

    @_check_types.do
    def __init__(self, capacity_vertices: int, tier: int = _arena_pool.TIER_SHORT, uid: int = 0):
        """
        Create the arena and its GL buffer.

        :param capacity_vertices: Number of slots.
        :type capacity_vertices: int

        :param tier: ``TIER_SHORT`` or ``TIER_LONG``.
        :type tier: int

        :param uid: Identifier of the arena; ``0`` takes a new one.
        :type uid: int
        """

        super().__init__(capacity_vertices, tier, uid)

        self._buffer = None
        self._create_buffer()

    @property
    @_check_types.do
    def buffer(self) -> int:
        """
        Name of the GL buffer.

        :returns: The buffer id.
        :rtype: int
        """

        return int(self._buffer)

    @classmethod
    @_check_types.do
    def _create_empty_array_buffer(cls, capacity_vertices: int) -> int:
        """
        Create an uninitialised GL buffer big enough for a number of slots.

        The new buffer is left bound to ``GL_ARRAY_BUFFER``.

        :param capacity_vertices: Number of slots.
        :type capacity_vertices: int

        :returns: The buffer id.
        :rtype: int
        """

        buffer_id = GL.glGenBuffers(1)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer_id)

        GL.glBufferData(GL.GL_ARRAY_BUFFER,
                        capacity_vertices * cls.STRIDE_BYTES,
                        None, GL.GL_DYNAMIC_DRAW)

        return int(buffer_id)

    @_check_types.do
    def _create_buffer(self) -> None:
        """
        Create this arena's buffer and unbind ``GL_ARRAY_BUFFER``.
        """

        self._buffer = self._create_empty_array_buffer(self.capacity_vertices)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

    @_check_types.do
    def _buffer_replaced(self) -> None:
        """
        React to :meth:`_rebuild` putting a new buffer in place of the old one.

        A subclass that points something else at the buffer (a texture buffer) points it
        at the new one here. The base does nothing.
        """

    @_arena_pool.LOCK.reads
    @_check_types.do
    def debug_metrics(self) -> dict:
        """
        Collect the state of the arena for debug output.

        :returns: Buffer id, capacity, used and free slots, allocation count, free
                  ranges and their statistics, tier and lock flag.
        :rtype: dict
        """

        free_ranges = list(self.free_ranges)

        return dict(buffer_id=self._buffer,
                    capacity_vertices=self.capacity_vertices,
                    used_vertices=self.used_vertices,
                    free_vertices=self.free_vertices,
                    allocation_count=len(self.allocations),
                    free_range_count=len(free_ranges),
                    largest_free_range=self.largest_free_range,
                    fragmentation=self.fragmentation,
                    free_ranges=free_ranges,
                    tier=self.tier,
                    locked=self.locked)

    @classmethod
    @_check_types.do
    def _gpu_copy(cls, src_buffer: int, dst_buffer: int, src_slot: int, dst_slot: int, slot_count: int) -> None:
        """
        Copy slots from one GL buffer to another on the GPU.

        The two buffers are left bound to the copy read and write targets.

        :param src_buffer: Buffer to read.
        :type src_buffer: int

        :param dst_buffer: Buffer to write.
        :type dst_buffer: int

        :param src_slot: First slot to read.
        :type src_slot: int

        :param dst_slot: First slot to write.
        :type dst_slot: int

        :param slot_count: Number of slots.
        :type slot_count: int
        """

        size = slot_count * cls.STRIDE_BYTES
        read_offset = src_slot * cls.STRIDE_BYTES
        write_offset = dst_slot * cls.STRIDE_BYTES

        GL.glBindBuffer(GL.GL_COPY_READ_BUFFER, src_buffer)
        GL.glBindBuffer(GL.GL_COPY_WRITE_BUFFER, dst_buffer)

        GL.glCopyBufferSubData(GL.GL_COPY_READ_BUFFER, GL.GL_COPY_WRITE_BUFFER,
                               read_offset, write_offset, size)

    @_arena_pool.LOCK.writes
    @_check_types.do
    def adopt(self, key: str, source: "BufferArena") -> None:
        """
        Move a model from another arena into this one, GPU to GPU with no CPU round trip.

        :param key: Key of the model.
        :type key: str

        :param source: Arena the model is in now; it frees the model afterwards.
        :type source: :class:`BufferArena`
        """

        source_alloc = source.get_allocation(key)
        alloc = self.allocate(key, source_alloc.count)

        self._gpu_copy(source.buffer, self.buffer, source_alloc.start, alloc.start, source_alloc.count)

        source.free(key)

    @_arena_pool.LOCK.writes
    @_check_types.do
    def _rebuild(self, capacity_vertices: int) -> None:
        """
        Copy every model, packed down, into a fresh buffer and drop the old one.

        Sliding in place is not possible because a copy inside one buffer may not
        overlap itself.

        :param capacity_vertices: Number of slots of the new buffer.
        :type capacity_vertices: int
        """

        moves = self.slide()
        new_buffer = self._create_empty_array_buffer(capacity_vertices)

        for _key, old_start, new_start, count in moves:
            self._gpu_copy(self._buffer, new_buffer, old_start, new_start, count)

        GL.glDeleteBuffers(1, [self._buffer])

        self._buffer = new_buffer
        self.capacity_vertices = capacity_vertices

        used = self.used_vertices
        if capacity_vertices > used:
            self.free_ranges = [(used, capacity_vertices - used)]
        else:
            self.free_ranges = []

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        GL.glBindBuffer(GL.GL_COPY_READ_BUFFER, 0)
        GL.glBindBuffer(GL.GL_COPY_WRITE_BUFFER, 0)

        self._buffer_replaced()

    @_arena_pool.LOCK.writes
    @_check_types.do
    def compact(self) -> bool:
        """
        Pack the models down so the free space is one block, keeping the capacity.

        An empty arena only has its free list reset.

        :returns: ``True`` when the buffer was rebuilt.
        :rtype: bool
        """

        if not self.allocations:
            self.free_ranges = [(0, self.capacity_vertices)]
            return False

        self._rebuild(self.capacity_vertices)
        return True

    @_arena_pool.LOCK.writes
    @_check_types.do
    def trim(self) -> bool:
        """
        Pack the models down and cut the capacity to what they use.

        :returns: ``True`` when the buffer was rebuilt; ``False`` for an empty arena.
        :rtype: bool
        """

        if not self.allocations:
            return False

        self._rebuild(self.used_vertices)
        return True

    @_check_types.do
    def destroy(self) -> None:
        """
        Delete the GL buffer.
        """

        GL.glDeleteBuffers(1, [self._buffer])
        self._buffer = None


class ArenaPoolBase:
    """
    The mechanics that every pool of arenas shares.

    A pool is a class with class-level state (like ``PooledVBOHandler``) that is
    never instantiated for this; it mixes this class in and fills in the hooks, from
    :meth:`_pool_arenas` to :meth:`_log_pass`.

    A change that a pass could do something about (a model freed or resized, a tier
    boundary crossed) calls :meth:`_request_maintenance`. That asks
    ``app.CallLater`` for ONE pass unless one is already asked for:
    ``_maintenance_pending`` is set when ``CallLater`` is called and cleared, in a
    ``finally``, when the pass has ended, however it ended.
    """

    # the main frame that owns the pools; the pass takes its 3D editor's GL context. One for all pools.
    _owner: weakref.ref | None = None

    _maintenance_pending: bool = False

    # set when a change needs a pass whatever the arenas look like (a tier boundary crossed); cleared when a pass has worked
    _dirty: bool = False

    @classmethod
    @_check_types.do
    def set_owner(cls, owner: "_mainframe.MainFrame") -> None:
        """
        Say which main frame owns the pools.

        The pass enters ``owner.editor3d.context`` before it touches a buffer. The pools
        import no canvas module, so they are handed the instance once at startup. Only a
        weak reference is kept.

        :param owner: The main frame.
        :type owner: :class:`~harness_designer.ui.mainframe.MainFrame`
        """

        ArenaPoolBase._owner = weakref.ref(owner)

    # ---- hooks -------------------------------------------------------------------------------------------------------

    @classmethod
    @_check_types.do
    def _pool_arenas(cls) -> list[BufferArena]:
        """
        Hook returning the pool's own list of arenas.

        It has to be the list itself, not a copy: steps that create or delete an arena
        add to it and remove from it.

        :returns: The arenas.
        :rtype: list[:class:`BufferArena`]

        :raises NotImplementedError: The pool did not implement it.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _compact_threshold(cls) -> float:
        """
        Hook giving the fragmentation at which an arena is compacted.

        :returns: The threshold.
        :rtype: float

        :raises NotImplementedError: The pool did not implement it.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _compact_min_free(cls) -> int:
        """
        Hook giving the free slots an arena needs before it is compacted.

        :returns: The slot count.
        :rtype: int

        :raises NotImplementedError: The pool did not implement it.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _long_capacity(cls) -> int:
        """
        Hook giving the capacity of a new long-tier arena.

        :returns: The slot count.
        :rtype: int

        :raises NotImplementedError: The pool did not implement it.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _short_capacity(cls) -> int:
        """
        Hook giving the capacity of a new short-tier arena.

        :returns: The slot count.
        :rtype: int

        :raises NotImplementedError: The pool did not implement it.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _desired_tiers(cls) -> dict[str, int]:
        """
        Hook giving the tier each allocation should be in.

        :returns: Tier by allocation key.
        :rtype: dict[str, int]

        :raises NotImplementedError: The pool did not implement it.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _make_arena(cls, op: _arena_pool.ArenaOp) -> BufferArena:
        """
        Hook building the arena that a ``create`` step names.

        :param op: The step; the arena takes ``op.capacity``, ``op.tier`` and ``op.uid``.
        :type op: :class:`~harness_designer.gl.arena_pool.ArenaOp`

        :returns: The new arena.
        :rtype: :class:`BufferArena`

        :raises NotImplementedError: The pool did not implement it.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _executed(cls, moved: list[tuple[str, BufferArena]], rebuilt: list[BufferArena]) -> None:
        """
        Hook called when a plan has been replayed.

        The pool tells whatever holds an arena or an offset what changed, and makes the
        copies visible to the other GL contexts.

        :param moved: Key of each moved model and the arena it is in now.
        :type moved: list[tuple[str, :class:`BufferArena`]]

        :param rebuilt: Arenas whose buffer or offsets changed.
        :type rebuilt: list[:class:`BufferArena`]

        :raises NotImplementedError: The pool did not implement it.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _log_pass(cls, ops: list[_arena_pool.ArenaOp], before: list, after: list) -> None:
        """
        Optional hook for debug output of a pass that did something.

        The base does nothing.

        :param ops: The steps that were run.
        :type ops: list[:class:`~harness_designer.gl.arena_pool.ArenaOp`]

        :param before: :meth:`BufferArena.debug_metrics` of every arena before the pass.
        :type before: list

        :param after: The same, after the pass.
        :type after: list
        """

    # ---- the mechanics ---------------------------------------------------------------------------------------------------

    @classmethod
    @_check_types.do
    def _maintenance_wanted(cls) -> bool:
        """
        Cheaply check whether a pass would have anything to do.

        The pass itself plans the details and may still find nothing.

        :returns: ``True`` when the pool is dirty, or an arena is empty, can be locked
                  and trimmed, should be compacted or could be drained into the others of
                  its tier.
        :rtype: bool
        """

        if cls._dirty:
            return True

        arenas = cls._pool_arenas()

        for arena in arenas:
            if arena.is_empty:
                return True

            if arena.tier == _arena_pool.TIER_LONG and arena.locked and arena.free_vertices > 0:
                return True

            if arena.should_compact(cls._compact_threshold(), cls._compact_min_free()):
                return True

        for tier in (_arena_pool.TIER_SHORT, _arena_pool.TIER_LONG):
            of_tier = [arena for arena in arenas if arena.tier == tier]
            if len(of_tier) < 2:
                continue

            free_total = sum(arena.free_vertices for arena in of_tier if not arena.locked)

            for arena in of_tier:
                # what the other arenas of the tier could take in (a locked arena takes nothing)
                if arena.locked:
                    others = free_total
                else:
                    others = free_total - arena.free_vertices

                if arena.used_vertices <= others:
                    return True

        return False

    @classmethod
    @_check_types.do
    def _request_maintenance(cls) -> None:
        """
        Ask ``app.CallLater`` for one pass at idle time.

        Nothing happens when a pass is already asked for, none is needed or there is no
        Qt application. From a thread other than the main one the request is handed to
        the main thread.
        """

        if cls._maintenance_pending:
            return

        qt_app = QtCore.QCoreApplication.instance()
        if qt_app is None:
            return

        # imported here: app.py imports the whole application, and this module is imported long before it
        from .. import app as _app

        if threading.get_ident() != MAIN_THREAD_ID:
            # the last reference to something pooled can be dropped on any thread, and a timer needs the main thread's event loop
            _app.CallAfter(cls._request_maintenance)
            return

        try:
            wanted = cls._maintenance_wanted()
        except Exception as err:  # NOQA
            _logger.traceback(err, f'{cls.__name__} arena maintenance check failed')
            return

        if not wanted:
            return

        cls._maintenance_pending = True
        _app.CallLater(cls._run_maintenance)

    @classmethod
    @_check_types.do
    def _run_maintenance(cls) -> None:
        """
        Callback of ``app.CallLater``: take the owner's GL context, plan and replay.

        A failure is logged and leaves the pool dirty for the next trigger.
        """

        try:
            if ArenaPoolBase._owner is None:
                raise RuntimeError('set_owner() has not been called')

            # context first, then the lock: write() ends with a glFinish, which needs the context
            with ArenaPoolBase._owner().editor3d.context, _vbo_lock.VBO_LOCK.write():
                cls._maintain()

            # only once the pass has worked: one that failed leaves the request standing for the next trigger
            cls._dirty = False
        except Exception as err:  # NOQA
            _logger.traceback(err, f'{cls.__name__} arena maintenance failed')
        finally:
            cls._maintenance_pending = False

    @classmethod
    @_check_types.do
    def _maintain(cls) -> bool:
        """
        Run one pass: plan, then replay the plan. Needs the GL context.

        :returns: ``True`` when the plan had any step.
        :rtype: bool
        """

        # Asked first: finding this out takes the pool's own locks, and none is asked for while the arenas' lock is held.
        desired = cls._desired_tiers()

        # held from the plan to the end of the replay, so nothing is freed or added between the two
        with _arena_pool.LOCK.write():
            ops = _arena_pool.plan(cls._pool_arenas(), desired, cls._long_capacity(), cls._short_capacity(),
                                   cls._compact_threshold(), cls._compact_min_free())

            if not ops:
                return False

            before = [arena.debug_metrics() for arena in cls._pool_arenas()]
            moved, rebuilt = cls._execute(ops)
            after = [arena.debug_metrics() for arena in cls._pool_arenas()]

        cls._executed(moved, rebuilt)
        cls._log_pass(ops, before, after)
        return True

    @classmethod
    @_check_types.do
    def _execute(cls, ops: list[_arena_pool.ArenaOp]) -> tuple[list, list]:
        """
        Replay the steps of a plan on the real buffers.

        :param ops: The steps, in order.
        :type ops: list[:class:`~harness_designer.gl.arena_pool.ArenaOp`]

        :returns: What :meth:`_executed` is given: ``(key, arena it is in now)`` for
                  every moved model, and the arenas whose buffer or offsets changed.
        :rtype: tuple[list, list]

        :raises ValueError: A step of an unknown kind.
        """

        pool = cls._pool_arenas()
        arenas = {arena.uid: arena for arena in pool}
        rebuilt: dict[int, BufferArena] = {}
        moved: list[tuple[str, BufferArena]] = []

        for op in ops:
            if op.kind == 'create':
                arena = cls._make_arena(op)
                pool.append(arena)
                arenas[op.uid] = arena
            elif op.kind == 'slide':
                arenas[op.uid].compact()
                rebuilt[op.uid] = arenas[op.uid]
            elif op.kind == 'move':
                target = arenas[op.uid]
                target.adopt(op.key, arenas[op.src])
                moved.append((op.key, target))
            elif op.kind == 'lock':
                arenas[op.uid].locked = True
            elif op.kind == 'trim':
                arenas[op.uid].trim()
                rebuilt[op.uid] = arenas[op.uid]
            elif op.kind == 'delete':
                arena = arenas.pop(op.uid)
                arena.destroy()
                pool.remove(arena)
                rebuilt.pop(op.uid, None)
            else:
                raise ValueError(f'unknown arena step {op.kind!r}')

        return moved, list(rebuilt.values())
