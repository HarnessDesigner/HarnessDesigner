# © 2025-2026 Kevin G. Schlosser

"""
GPU vertex buffers for the meshes that are drawn.

A mesh is one packed float32 array, ``[positions | smooth normals | face
normals]``, with ``count * 3`` floats in each block. The vertices are in local
(model) space: position, rotation and scale are given to the shader as
uniforms, so moving an object never touches its buffer.

* :class:`PooledVBOHandler`: One handler per model id, shared by every object
                             that uses the model. Models are sub-allocated
                             from large arena buffers; primitives get a buffer
                             of their own.
* :class:`NonPooledVBOHandler`: A private buffer for one mesh that its owner
                                rewrites, such as overlay and gizmo geometry.
"""

from typing import TYPE_CHECKING, Union as _Union

import ctypes
import threading
import weakref
import numpy as np
from OpenGL import GL
from PySide6 import QtGui

from .. import config as _config
from .. import logger as _logger
from .. import utils as _utils
from ..geometry import point as _point
from ..geometry import angle as _angle
from .. import check_types as _check_types
from . import arena_pool as _arena_pool
from . import arena_buffer as _arena_buffer
from . import vbo_lock as _vbo_lock

if TYPE_CHECKING:
    from ..database.global_db import model3d as _model3d
    from ..ui import mainframe as _mainframe
    from .shaders import program as _shader_program


# Triangle-soup vertices in a long-term model arena (one holding models with two or more users). A long arena is locked
# when a model moving to the long tier does not fit in it, and a locked one is trimmed to the space it uses, so this is only
# how large an open one is.
MODEL_ARENA_CAPACITY_VERTICES = 4000000
# A short-term arena (models with fewer than two users) is half the size of a long-term one and is never trimmed.
MODEL_ARENA_SHORT_CAPACITY_VERTICES = MODEL_ARENA_CAPACITY_VERTICES // 2
# How many users make a model long-term.
MODEL_TIER_LONG_REFS = 2
# Compaction threshold: rebuild arena when free-space fragmentation reaches this ratio.
MODEL_ARENA_FRAGMENTATION_THRESHOLD = 0.35
# Avoid rebuilding for tiny holes until at least this many vertices are reclaimable.
MODEL_ARENA_MIN_FREE_VERTICES = 4096

_FLOAT_SIZE = np.dtype(np.float32).itemsize

# Geometry is stored as one packed array per mesh:
# [positions | smooth normals | face normals], each block count*3 floats.
# Every vertex therefore occupies 9 floats of buffer storage.
FLOATS_PER_VERTEX = 9
VERTEX_STRIDE_BYTES = FLOATS_PER_VERTEX * _FLOAT_SIZE

Config = _config.Config


class _MeshArena(_arena_buffer.BufferArena):
    """
    One GPU buffer that model meshes are sub-allocated from; a slot is a vertex.

    The bookkeeping is :class:`~harness_designer.gl.arena_pool.ArenaMap` and the
    buffer mechanics (moving a model to another arena, packing down, trimming) are
    :class:`~harness_designer.gl.arena_buffer.BufferArena`; what is left here is
    how a mesh is written into it.
    """

    STRIDE_BYTES: int = VERTEX_STRIDE_BYTES

    @_check_types.do
    def upload(self, key: str, data: np.ndarray) -> None:
        """
        Write a mesh into the part of the buffer allocated to it.

        :param key: Allocation key, the id of the model.
        :type key: str

        :param data: Packed mesh array, ``FLOATS_PER_VERTEX`` floats for every vertex
                     of the allocation.
        :type data: numpy.ndarray

        :raises ValueError: If the array length does not match the allocation.
        """

        alloc = self.get_allocation(key)

        if len(data) != alloc.count * FLOATS_PER_VERTEX:
            raise ValueError('packed array length does not match the allocation: '
                             f'expected {alloc.count * FLOATS_PER_VERTEX} floats, '
                             f'got {len(data)}')

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._buffer)

        GL.glBufferSubData(GL.GL_ARRAY_BUFFER, alloc.start * VERTEX_STRIDE_BYTES,
                           data.nbytes, data)

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)


VBO_TYPE_PRIMITIVE = 0
VBO_TYPE_MODEL = 1


# Storage-key suffixes for the moment a VBO is replaced before the cleanup
# callback of the one it replaces has run -- see VBOSingleton. They are only ever
# appended to the KEY an entry is stored under, never to the VBO's own id (which
# is also its arena allocation key).
_OLD = '_old'
_NEW = '_new'


class VBOSingleton(type):
    """
    Metaclass that keeps one vertex buffer handler per id.

    Calling the class with an id that already has a live handler returns that
    handler. Primitives are held by a strong reference. Models are held by a weak
    reference whose callback frees the arena allocation.

    That callback can run late (for an object in a reference cycle, whenever the
    garbage collector gets to it), even after a new handler with the same id has
    been asked for. A dead entry found at that point is stored aside under
    ``<id>_old``, its allocation is freed right then, and the replacement is stored
    under ``<id>_new`` until the old callback moves it back under ``<id>``.
    """

    _instances = {}
    _primitives = {}

    # Storage keys currently carrying the _OLD / _NEW suffix, tracked here rather
    # than found by looking at how a key ends: a real id can end in "_old" or
    # "_new" (a word in a Text, say) and must never be mistaken for one of these.
    _retired = set()
    _replacements = set()

    # _instances/_primitives are shared across every class using this
    # metaclass (not reset per-subclass) and are touched both from here and
    # from external call sites (PooledVBOHandler._clear_model_vaos_for_arena/
    # evict, part_orientation.py) plus _remove_ref firing as a weakref
    # callback on whatever thread drops the last reference. See
    # _EntrySingleton (global_db/bases.py) for why unsynchronized concurrent
    # mutation of a dict like this corrupts its internal structure -- same
    # fix applied here for consistency/defense-in-depth. RLock so a call
    # already holding it (e.g. __call__ triggering _remove_ref indirectly)
    # can safely re-enter.
    _instances_lock = threading.RLock()

    # A model VBO is held by weak reference, and when the callback that removes
    # its entry (and frees its arena allocation) runs is not something to count
    # on: for an object that is part of a reference cycle it runs whenever the
    # garbage collector gets to it, which can be at any point in any code -- so
    # it can run AFTER a new VBO with the same id has been asked for. The entry
    # is then dead but its callback is still to come (and the collector clears
    # every dead reference before it calls any of their callbacks, so one of
    # those can itself ask for this id). Entries are matched to a callback by weak-reference
    # identity, so that callback could never remove the newer entry -- but both
    # VBOs use the id as their arena allocation key, so it could free the newer
    # one's allocation. So a stale entry found by __call__ is set aside and its
    # replacement stored beside it:
    #
    #   <id>       -> dead reference     becomes    <id>_old   (its allocation is
    #                                                freed right then; its callback
    #                                                will free nothing)
    #   (new VBO)                                   <id>_new
    #
    # and the old one's callback then drops its own key and moves <id>_new back
    # under <id>. If the replacement dies first, its callback frees the allocation
    # and drops <id>_new, and the old one's later callback only drops its own key.

    @classmethod
    @_check_types.do
    def _live(cls, key: str) -> _Union["VBOHandlerBase", None]:
        """
        Get the handler stored under a key, if it is still alive.

        The weak reference is dereferenced ONCE and the result returned as a strong
        reference. Checking that a reference is alive and then dereferencing it again
        is not safe: the garbage collector can run in between (any allocation can start
        it) and clear it.

        :param key: Storage key in ``_instances``.
        :type key: str

        :returns: The handler, or ``None``.
        :rtype: :class:`VBOHandlerBase` | None
        """

        ref = cls._instances.get(key)

        if ref is None:
            return None

        return ref()

    @classmethod
    @_check_types.do
    def _remove_ref(cls, ref: weakref.ref) -> None:
        """
        Weak reference callback: drop a dead model entry and free its allocation.

        The entry is found by the identity of the weak reference. The old half of a
        replaced pair frees nothing, as its allocation now belongs to its replacement,
        which is moved back under the plain key.

        :param ref: The weak reference whose handler was collected.
        :type ref: weakref.ref
        """

        # The collector can run this in the middle of this thread's own work on the arenas. It takes locks of its own, so it
        # waits until the thread is out of that one.
        if _arena_pool.LOCK.defer(cls._remove_ref, ref):
            return

        with cls._instances_lock:
            for key, value in cls._instances.items():
                if value == ref:
                    break
            else:
                return

            if key in cls._retired:
                # The OLD one of a pair: its allocation was freed when it was set
                # aside and now belongs to its replacement, so free nothing. Drop
                # this entry and put the replacement back under the plain key.
                cls._retired.discard(key)
                del cls._instances[key]

                new_key = key[:-len(_OLD)] + _NEW
                if new_key in cls._replacements:
                    cls._replacements.discard(new_key)
                    cls._instances[key[:-len(_OLD)]] = cls._instances.pop(new_key)

                return

            if key in cls._replacements:
                # The replacement died before the old one's callback ran: it owns
                # the allocation for the id, so free it. The old one's callback
                # will find nothing to move back.
                cls._replacements.discard(key)
                PooledVBOHandler.release_model_allocation(key[:-len(_NEW)])
                del cls._instances[key]
                return

            PooledVBOHandler.release_model_allocation(key)

            del cls._instances[key]

    @_check_types.do
    def get(cls, id_: str) -> _Union["VBOHandlerBase", None]:
        """
        Get the live handler with an id, without creating one.

        It is a single step that returns a strong reference. ``id_ in cls`` followed by
        ``cls(id_)`` is two steps, and the garbage collector can clear the reference
        between them.

        :param id_: Id of the model or primitive.
        :type id_: str

        :returns: The handler, or ``None`` if there is no live one.
        :rtype: :class:`VBOHandlerBase` | None
        """

        with cls._instances_lock:
            instance = cls._live(id_)

            if instance is None:
                instance = cls._live(id_ + _NEW)

            if instance is None:
                instance = cls._primitives.get(id_)

            return instance

    @_check_types.do
    def __contains__(cls, item: str) -> bool:
        """
        Test whether a live handler with an id exists.

        A model entry whose handler has been collected does not count, even if its
        callback has not run yet. The id's own key is looked at first, then its
        replacement's key (see the class docstring).

        :param item: Id of the model or primitive.
        :type item: str

        :returns: ``True`` if there is one.
        :rtype: bool
        """

        with cls._instances_lock:
            if cls._live(item) is not None or cls._live(item + _NEW) is not None:
                return True

            return item in cls._primitives

    @_check_types.do
    def _existing(cls, id_: str, arena_kind: int) -> _Union["VBOHandlerBase", None]:
        """
        Get the handler ``cls(id_)`` would return without building one.

        The caller must hold ``_instances_lock``.

        :param id_: Id of the model or primitive.
        :type id_: str

        :param arena_kind: ``VBO_TYPE_PRIMITIVE`` or ``VBO_TYPE_MODEL``.
        :type arena_kind: int

        :returns: The handler, or ``None``.
        :rtype: :class:`VBOHandlerBase` | None
        """

        if arena_kind == VBO_TYPE_PRIMITIVE:
            return cls._primitives.get(id_)

        instance = cls._live(id_)

        if instance is None:
            instance = cls._live(id_ + _NEW)

        return instance

    @_check_types.do
    def __call__(cls, id_: str, data: np.ndarray | None = None,
                 count: int = 0,
                 aabb: np.ndarray | None = None,
                 obb: np.ndarray | None = None,
                 *, endpoint: _point.Point | None = None,
                 arena_kind: int = VBO_TYPE_MODEL) -> "PooledVBOHandler":
        """
        Get the handler with an id, creating it if there is none.

        Creating one writes a buffer, so ``VBO_LOCK`` is taken for writing before
        ``_instances_lock``. If a dead entry is still waiting for its callback, it is
        set aside and the new handler stored beside it. The arguments after *id_* are
        only used when a handler is built.

        :param id_: Id of the model or primitive; also the arena allocation key.
        :type id_: str

        :param data: Packed mesh array. Required to build a handler.
        :type data: numpy.ndarray | None

        :param count: Vertex count, see
                      :meth:`VBOHandlerBase._normalize_vertex_count`.
        :type count: int

        :param aabb: Local axis-aligned box (two corners); computed from the mesh if
                     ``None``.
        :type aabb: numpy.ndarray | None

        :param obb: Local oriented box (eight corners); computed if ``None``.
        :type obb: numpy.ndarray | None

        :param endpoint: Stored on the handler as ``endpoint``.
        :type endpoint: :class:`~harness_designer.geometry.point.Point` | None

        :param arena_kind: ``VBO_TYPE_PRIMITIVE`` or ``VBO_TYPE_MODEL``.
        :type arena_kind: int

        :returns: The handler for *id_*.
        :rtype: :class:`PooledVBOHandler`
        """

        with cls._instances_lock:
            instance = cls._existing(id_, arena_kind)

        if instance is not None:
            return instance

        # Building one writes a buffer. VBO_LOCK comes before _instances_lock (maintenance holds it and then takes that).
        with _vbo_lock.VBO_LOCK.write(), cls._instances_lock:
            if arena_kind == VBO_TYPE_PRIMITIVE:
                if id_ not in cls._primitives:
                    instance = super().__call__(
                        id_, data, count, aabb, obb,
                        endpoint=endpoint, arena_kind=arena_kind)

                    cls._primitives[id_] = instance
                else:
                    instance = cls._primitives[id_]

            elif (instance := cls._live(id_)) is not None:
                pass

            elif (instance := cls._live(id_ + _NEW)) is not None:
                pass

            elif id_ not in cls._instances:
                instance = super().__call__(
                        id_, data, count, aabb, obb,
                        endpoint=endpoint, arena_kind=arena_kind)

                cls._instances[id_] = weakref.ref(instance, cls._remove_ref)

            else:
                # A dead entry whose cleanup callback hasn't run yet: set it
                # aside, free its allocation now (the new VBO gets its own --
                # the sizes can differ), and store the new one beside it.
                old_key = id_ + _OLD
                new_key = id_ + _NEW

                # An older pair still waiting on its callback: that callback
                # will find nothing to match and do nothing.
                cls._instances.pop(old_key, None)
                cls._retired.discard(old_key)

                cls._instances[old_key] = cls._instances.pop(id_)
                cls._retired.add(old_key)

                PooledVBOHandler.release_model_allocation(id_)

                try:
                    instance = super().__call__(
                        id_, data, count, aabb, obb,
                        endpoint=endpoint, arena_kind=arena_kind)
                except BaseException:
                    # Nothing was created -- put things back as they were.
                    cls._instances[id_] = cls._instances.pop(old_key)
                    cls._retired.discard(old_key)
                    raise

                cls._instances[new_key] = weakref.ref(instance, cls._remove_ref)
                cls._replacements.add(new_key)

            return instance


class VBOHandlerBase:
    """
    Base class of the vertex buffer handlers: one mesh and how to draw it.

    It holds the packed mesh array, the local bounding boxes and one vertex array
    object per OpenGL context. A subclass decides where the mesh lives on the GPU
    (:meth:`_create_vbo` and :meth:`_attribute_offsets`).

    * local_aabb: Two corners of the mesh's axis-aligned box in local space.
    * local_obb: Eight corners of its box in local space.
    * endpoint: Optional point given by the creator.
    """

    @_check_types.do
    def __init__(self, data: np.ndarray | None = None,
                 count: int = 0,
                 aabb: np.ndarray | None = None,
                 obb: np.ndarray | None = None,
                 *, endpoint: _point.Point | None = None):
        """
        Keep the mesh and work out its local bounding boxes.

        No GPU buffer is made here, but a current OpenGL context is required.

        :param data: Packed mesh array. Required despite the default.
        :type data: numpy.ndarray | None

        :param count: Vertex count, see :meth:`_normalize_vertex_count`.
        :type count: int

        :param aabb: Stored local axis-aligned box (two corners); computed from the
                     mesh if ``None``.
        :type aabb: numpy.ndarray | None

        :param obb: Stored local oriented box (eight corners); computed if ``None``.
        :type obb: numpy.ndarray | None

        :param endpoint: Stored on the handler as ``endpoint``.
        :type endpoint: :class:`~harness_designer.geometry.point.Point` | None

        :raises RuntimeError: If no OpenGL context is current.

        :raises ValueError: If *data* is ``None``, or its length and *count* do not
                            agree.
        """

        _ = self.ctx

        if data is None:
            raise ValueError('packed mesh data is required')

        self._vbo = None

        self.endpoint = endpoint

        self._vaos: dict[int, int] = {}
        self._data = data
        self._vert_count = self._normalize_vertex_count(count, len(data))

        if aabb is None:
            self.local_aabb = self._compute_local_aabb()
        else:
            self.local_aabb = np.asarray(aabb, dtype=np.float32).reshape(2, 3)

        if obb is None:
            self.local_obb = self._compute_local_obb()
        else:
            self.local_obb = np.asarray(obb, dtype=np.float32).reshape(8, 3)

    @_check_types.do
    def _compute_local_aabb(self) -> np.ndarray:
        """
        Compute the axis-aligned box of the mesh in local space.

        The boxes of a model are calculated when it is converted and stored in the
        database; only primitives (and legacy rows without stored boxes) compute them
        from the mesh here.

        :returns: 2 x 3 float32 array: the minimum and the maximum corner.
        :rtype: numpy.ndarray
        """

        # Bounding volumes are calculated once when a model is converted
        # and stored in the database; only primitives (and legacy rows
        # without stored bounds) compute them from the mesh here.
        p1, p2 = _utils.compute_aabb(self.vertices.reshape(-1, 3))

        local_aabb = np.array([p1.as_numpy, p2.as_numpy], dtype=np.float32)
        return local_aabb

    @_check_types.do
    def _compute_local_obb(self) -> np.ndarray:
        """
        Compute the box of the mesh as eight corners, from its axis-aligned box.

        :returns: The corners as made by ``utils.compute_obb``.
        :rtype: numpy.ndarray
        """

        local_aabb = self._compute_local_aabb().reshape(2, 3)
        p1 = _point.Point(*[float(str(item)) for item in local_aabb[0].tolist()])
        p2 = _point.Point(*[float(str(item)) for item in local_aabb[1].tolist()])

        local_obb = _utils.compute_obb(p1, p2)

        return local_obb

    @staticmethod
    @_check_types.do
    def _normalize_vertex_count(count: int, array_len: int) -> int:
        """
        Work out the vertex count of a packed array and check the given one.

        :param count: The caller's count. 0 or less is ignored; otherwise it may be
                      the vertex count, or one of the legacy forms ``count * 3``
                      (position floats) and ``count * 9`` (all floats).
        :type count: int

        :param array_len: Number of floats in the packed array.
        :type array_len: int

        :returns: Number of vertices in the array.
        :rtype: int

        :raises ValueError: If *array_len* is not a multiple of ``FLOATS_PER_VERTEX``
                            or *count* matches none of the accepted forms.
        """

        if array_len % FLOATS_PER_VERTEX != 0:
            raise ValueError('packed array length must be divisible by '
                             f'{FLOATS_PER_VERTEX}')

        vert_count = array_len // FLOATS_PER_VERTEX

        count = int(count)
        # Tolerate legacy counts expressed as float counts (count * 9) or
        # flattened position counts (count * 3).
        if count > 0 and count not in (
            vert_count, vert_count * 3, vert_count * FLOATS_PER_VERTEX
        ):
            raise ValueError(f'vertex count {count} does not match the '
                             f'packed array ({vert_count} vertices)')

        return vert_count

    @classmethod
    @_check_types.do
    def _log_debug(cls, *args) -> None:
        """
        Write a block of text to the debug log.

        :param args: Passed on to ``logger.debug_block``.
        """

        _logger.debug_block(*args)

    @staticmethod
    @_check_types.do
    def _is_vbo_debug_enabled() -> bool:
        """
        Test whether debug logging is switched on.

        :returns: ``Config.logging.log_debug``, or ``False`` if it cannot be read.
        :rtype: bool
        """

        try:
            return bool(Config.logging.log_debug)
        except Exception:  # NOQA
            return False

    @property
    @_check_types.do
    def is_dirty(self) -> bool:
        """
        Whether the current context's vertex array is out of date.

        :returns: Always ``False`` here; see :class:`NonPooledVBOHandler`.
        :rtype: bool
        """

        return False

    @_check_types.do
    def render_angle(self, angle: _angle.Angle) -> _angle.Angle:
        """
        Get the angle the owner should be drawn and boxed with.

        :class:`~harness_designer.objects.objectsvar.base_var.BaseVar` asks this in
        ``_render_geometry``, ``_compute_obb`` and ``_compute_aabb`` instead of reading
        its ``_angle`` directly. A handler that has to show a different orientation
        than the object's stored angle (currently only ``shapes.text.Text``, while
        camera tracking is on) overrides this one method, and drawing and picking
        (which both come from the boxes) then agree, whatever triggered the recompute.

        :param angle: The owner's own angle.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`

        :returns: *angle* unchanged, as for every ordinary mesh.
        :rtype: :class:`~harness_designer.geometry.angle.angle.Angle`
        """

        return angle

    @_check_types.do
    def _attribute_offsets(self) -> tuple[int, int, int, int]:
        """
        Say where the mesh lives. Subclasses must implement this.

        :returns: ``(buffer id, position offset, smooth normal offset, face normal
                  offset)``, the offsets in bytes.
        :rtype: tuple[int, int, int, int]

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @classmethod
    @_check_types.do
    def _create_vbo(cls, data: np.ndarray) -> int:
        """
        Create a GPU buffer holding a mesh. Subclasses must implement this.

        :param data: Packed mesh array.
        :type data: numpy.ndarray

        :returns: The buffer id.
        :rtype: int

        :raises NotImplementedError: Always.
        """

        raise NotImplementedError

    @_check_types.do
    def _clear_vaos(self) -> None:
        """
        Forget every vertex array, deleting the current context's one.

        A vertex array object is not shared between contexts: its id means something
        only in the context that made it. Only the current context's can be deleted
        here (deleting another context's id would delete an unrelated one of this
        context). The other contexts' entries are dropped, so each of them builds a new
        one the next time it draws.
        """

        # A VAO is not shared between contexts: its id means something only in the context that made it. Only the VAO of the
        # current context can be deleted here; deleting another context's id would delete an unrelated VAO of this one. The
        # other contexts' entries are dropped, so each of them builds a new VAO the next time it draws.
        ctx = QtGui.QOpenGLContext.currentContext()
        if ctx is not None:
            vao = self._vaos.get(id(ctx))
            if vao is not None:
                self._release_vao(vao)

        self._vaos.clear()

    @property
    @_check_types.do
    def ctx(self) -> QtGui.QOpenGLContext:
        """
        The OpenGL context that is current on this thread.

        :returns: The current context.
        :rtype: PySide6.QtGui.QOpenGLContext

        :raises RuntimeError: If no context is current.
        """

        ctx = QtGui.QOpenGLContext.currentContext()
        if ctx is None:
            raise RuntimeError('context has not been acquired')

        return ctx

    @_check_types.do
    def release(self) -> None:
        """
        Delete the current context's vertex array for this mesh, if it has one.

        :raises RuntimeError: If no context is current.
        """

        ctx = self.ctx
        ctx_id = id(ctx)

        vao = self._vaos.pop(ctx_id, None)
        if vao is not None:
            self._release_vao(vao)

    @staticmethod
    @_check_types.do
    def _release_vao(vao: int | None) -> None:
        """
        Delete a vertex array object, ignoring OpenGL errors.

        :param vao: Id of the vertex array, or ``None`` to do nothing.
        :type vao: int | None
        """

        if vao is not None:
            try:
                GL.glDeleteVertexArrays(1, [vao])
            except Exception:  # NOQA
                pass

    @staticmethod
    @_check_types.do
    def _release_vbo(vbo: int | None = None) -> None:
        """
        Delete a GPU buffer, ignoring OpenGL errors.

        :param vbo: Id of the buffer, or ``None`` to do nothing.
        :type vbo: int | None
        """

        if vbo is not None:
            try:
                GL.glDeleteBuffers(1, [vbo])
            except Exception:  # NOQA
                pass

    @_check_types.do
    def get_aspect(self) -> tuple[float, float]:
        """
        Get the proportions of the mesh's local axis-aligned box.

        Width is the x extent, height the y extent and length the z extent.

        :returns: ``(width / height, width / length, height / length)``.
        :rtype: tuple[float, float, float]
        """

        p1, p2 = self.local_aabb

        x1, y1, z1 = float(p1[0]), float(p1[1]), float(p1[2])
        x2, y2, z2 = float(p2[0]), float(p2[1]), float(p2[2])

        width = x2 - x1
        height = y2 - y1
        length = z2 - z1

        w_h_aspect = width / height
        w_l_aspect = width / length
        h_l_aspect = height / length

        return w_h_aspect, w_l_aspect, h_l_aspect

    @property
    @_check_types.do
    def data(self) -> np.ndarray:
        """
        The whole packed mesh array.

        :returns: Positions, smooth normals and face normals.
        :rtype: numpy.ndarray
        """

        return self._data

    @property
    @_check_types.do
    def vertices(self) -> np.ndarray:
        """
        The position block of the packed array.

        :returns: ``vertex_count * 3`` floats.
        :rtype: numpy.ndarray
        """

        return self._data[:self._vert_count * 3]

    @property
    @_check_types.do
    def smooth_normals(self) -> np.ndarray:
        """
        The smooth normal block of the packed array.

        :returns: ``vertex_count * 3`` floats.
        :rtype: numpy.ndarray
        """

        return self._data[self._vert_count * 3:self._vert_count * 6]

    @property
    @_check_types.do
    def face_normals(self) -> np.ndarray:
        """
        The face (flat) normal block of the packed array.

        :returns: ``vertex_count * 3`` floats.
        :rtype: numpy.ndarray
        """

        return self._data[self._vert_count * 6:]

    @property
    @_check_types.do
    def vertex_count(self) -> int:
        """
        Number of vertices in the mesh.

        :returns: The vertex count.
        :rtype: int
        """

        return self._vert_count

    @property
    @_check_types.do
    def faces(self) -> None:
        """
        Face indices; there are none, as the mesh is a triangle soup.

        :returns: Always ``None``.
        :rtype: None
        """

        return None

    @_check_types.do
    def render(self, program: _Union["_shader_program.FacesProgram", "_shader_program.EdgesProgram", "_shader_program.VerticesProgram", "_shader_program.TextureProgram", "_shader_program.InkProgram"],
               position: _point.Point, angle: _angle.Angle, scale: _point.Point,
               smooth: bool | None) -> None:
        """
        Set the mesh's per-draw transform uniforms, then draw it.

        The handler sets the uniforms itself so that a compound handler
        (``shapes.text.Text``, one draw call per word) can compute a position,
        rotation and scale for each of its parts: only here are both the transform
        known and the draw call issued.

        ``VBO_LOCK`` is read from looking up where the mesh is until it has been
        drawn, so it cannot move in between.

        :param program: Shader program to set the uniforms on, already in use.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram` |
                       :class:`~harness_designer.gl.shaders.program.EdgesProgram` |
                       :class:`~harness_designer.gl.shaders.program.VerticesProgram` |
                       :class:`~harness_designer.gl.shaders.program.TextureProgram`

        :param position: Position of the mesh.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: Orientation of the mesh.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`

        :param scale: Scale of the mesh per axis.
        :type scale: :class:`~harness_designer.geometry.point.Point`

        :param smooth: ``True`` for smooth normals, ``False`` for flat ones, ``None``
                       to leave ``normalMode`` alone (for gizmos that never set it).
        :type smooth: bool | None

        :raises RuntimeError: If no context is current.
        """

        ctx = self.ctx
        ctx_id = id(ctx)

        if smooth is not None and program.has_normal_mode:
            # gl/shaders/faces.py and edges.py both resolve normalMode as
            # "0 -> smooth normal, anything else -> face (flat) normal" --
            # int(not smooth) is therefore the correct mapping (smooth=True
            # -> normalMode=0 -> smooth shading), not int(smooth).
            program.normal_mode = int(not smooth)

        # the arrays already hold what the card takes: no turning each number into text and back
        program.position = tuple(position.as_numpy.tolist())
        program.rotation = angle.as_quat_numpy.tolist()
        program.scale = tuple(scale.as_numpy.tolist())

        # Attribute offsets (including the arena allocation base) are baked
        # into the VAO, so drawing always starts at vertex 0.  Compaction
        # moves allocations but also clears the affected VAOs, which forces
        # a re-acquire with fresh offsets.
        # held from looking up where the mesh is to drawing it, so it cannot move in between
        with _vbo_lock.VBO_LOCK.read():
            if ctx_id not in self._vaos:
                self.acquire()

            vao = self._vaos[ctx_id]
            GL.glBindVertexArray(vao)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, self._vert_count)
            GL.glBindVertexArray(0)

    @_check_types.do
    def render_raw(self, program: _Union["_shader_program.FacesProgram", "_shader_program.EdgesProgram", "_shader_program.VerticesProgram", "_shader_program.InkProgram"],
                   position: tuple[float, float, float], rotation: list[float], scale: tuple[float, float, float],
                   smooth: bool | None, first: int = 0, count: int | None = None) -> None:
        """
        :meth:`render` for plain floats, optionally drawing only part of the mesh.

        For a caller that already holds floats and wants a range of the mesh: no
        ``Point`` / ``Angle`` objects, no ``float(str(v))`` round trip per component
        (about half of what a :meth:`render` call spends in Python), and optionally
        only the vertices ``first`` to ``first + count`` (a protractor draws its one
        hovered tick out of the single mesh that holds all 360).

        The exact types matter once this is compiled: they are what the program's
        setters are hinted with.

        :param program: Shader program to set the uniforms on, already in use.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram` |
                       :class:`~harness_designer.gl.shaders.program.EdgesProgram` |
                       :class:`~harness_designer.gl.shaders.program.VerticesProgram`

        :param position: Position ``(x, y, z)``.
        :type position: tuple[float, float, float]

        :param rotation: Rotation quaternion ``[w, x, y, z]``.
        :type rotation: list[float]

        :param scale: Scale ``(x, y, z)``.
        :type scale: tuple[float, float, float]

        :param smooth: As in :meth:`render`.
        :type smooth: bool | None

        :param first: First vertex to draw.
        :type first: int

        :param count: Number of vertices to draw; ``None`` draws to the end.
        :type count: int | None

        :raises RuntimeError: If no context is current.
        """

        ctx_id = id(self.ctx)

        if smooth is not None and program.has_normal_mode:
            program.normal_mode = int(not smooth)

        program.position = position
        program.rotation = rotation
        program.scale = scale

        with _vbo_lock.VBO_LOCK.read():
            if ctx_id not in self._vaos:
                self.acquire()

            if count is None:
                count = self._vert_count - first

            GL.glBindVertexArray(self._vaos[ctx_id])
            GL.glDrawArrays(GL.GL_TRIANGLES, first, count)
            GL.glBindVertexArray(0)

    @_check_types.do
    def acquire(self) -> None:
        """
        Build the current context's vertex array for the mesh, if it has none.

        The attribute offsets, including the arena allocation base, are baked into it.

        :raises RuntimeError: If no context is current.
        """

        ctx = self.ctx

        ctx_id = id(ctx)
        if ctx_id in self._vaos:
            return

        (buffer_id, pos_offset, smooth_offset, face_offset) = self._attribute_offsets()

        vao = GL.glGenVertexArrays(1)
        GL.glBindVertexArray(vao)

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer_id)

        GL.glEnableVertexAttribArray(0)
        GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, GL.GL_FALSE, 0,
                                 ctypes.c_void_p(pos_offset))

        GL.glEnableVertexAttribArray(1)
        GL.glVertexAttribPointer(1, 3, GL.GL_FLOAT, GL.GL_FALSE, 0,
                                 ctypes.c_void_p(smooth_offset))

        GL.glEnableVertexAttribArray(2)
        GL.glVertexAttribPointer(2, 3, GL.GL_FLOAT, GL.GL_FALSE, 0,
                                 ctypes.c_void_p(face_offset))

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        GL.glBindVertexArray(0)

        self._vaos[ctx_id] = vao


class NonPooledVBOHandler(VBOHandlerBase):
    """
    A mesh in a private buffer that is not shared between objects.

    The buffer can be rewritten with :meth:`update`. Each context's vertex array
    is then marked dirty and has its offsets set again on its next draw.
    """

    @_check_types.do
    def __init__(self, data: np.ndarray | None = None,
                 count: int = 0,
                 aabb: np.ndarray | None = None,
                 obb: np.ndarray | None = None,
                 *, endpoint: _point.Point | None = None):
        """
        Keep the mesh and upload it to a new buffer.

        :param data: Packed mesh array. Required despite the default.
        :type data: numpy.ndarray | None

        :param count: Vertex count, see
                      :meth:`VBOHandlerBase._normalize_vertex_count`.
        :type count: int

        :param aabb: Local axis-aligned box; computed from the mesh if ``None``.
        :type aabb: numpy.ndarray | None

        :param obb: Local oriented box; computed if ``None``.
        :type obb: numpy.ndarray | None

        :param endpoint: Stored on the handler as ``endpoint``.
        :type endpoint: :class:`~harness_designer.geometry.point.Point` | None
        """

        super().__init__(data, count, aabb, obb, endpoint=endpoint)
        with _vbo_lock.VBO_LOCK.write():
            self._vbo = self._create_vbo(self._data)

        self._dirty_vaos = {}

    @_vbo_lock.writes
    @_check_types.do
    def release(self) -> None:
        """
        Delete the current context's vertex array and, if it was the last, the buffer.

        :raises RuntimeError: If no context is current.
        """

        super().release()

        if self._vaos:
            return

        self._release_vbo(self._vbo)
        self._vbo = None

    @_check_types.do
    def _attribute_offsets(self) -> tuple[int, int, int, int]:
        """
        Say where the mesh lives in the private buffer.

        :returns: ``(buffer id, position offset, smooth normal offset, face normal
                  offset)``, the offsets in bytes.
        :rtype: tuple[int, int, int, int]
        """

        count = self._vert_count
        buffer_id = self._vbo
        base = 0

        block_size = count * 3 * _FLOAT_SIZE

        return int(buffer_id), int(base), int(base + block_size), int(base + 2 * block_size)

    @_check_types.do
    def acquire(self) -> None:
        """
        Build the current context's vertex array, noting it as up to date if new.

        :raises RuntimeError: If no context is current.
        """

        ctx = self.ctx
        ctx_id = id(ctx)

        if ctx_id not in self._vaos:
            self._dirty_vaos[ctx_id] = False

        super().acquire()

    @classmethod
    @_check_types.do
    def _create_vbo(cls, data: np.ndarray, vbo: int | None = None) -> int:
        """
        Upload a mesh to a buffer with ``GL_DYNAMIC_DRAW``.

        :param data: Packed mesh array.
        :type data: numpy.ndarray

        :param vbo: Buffer to re-fill; a new one is made if ``None``.
        :type vbo: int | None

        :returns: The buffer id.
        :rtype: int

        :raises RuntimeError: If OpenGL reports an error; the buffer is deleted.
        """

        if vbo is None:
            vbo = GL.glGenBuffers(1)

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo)

        # with error checking off an error from an earlier call is still waiting: take it, so the check below is
        # about this call alone
        GL.glGetError()

        GL.glBufferData(GL.GL_ARRAY_BUFFER, data.nbytes, data, GL.GL_DYNAMIC_DRAW)

        err = GL.glGetError()
        if err != GL.GL_NO_ERROR:
            cls._release_vbo(vbo)

            raise RuntimeError(f"OpenGL error creating mesh buffer: {err}")

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

        return vbo

    @_vbo_lock.writes
    @_check_types.do
    def update(self, data: np.ndarray, count: int) -> None:
        """
        Replace the mesh, keeping the same buffer.

        Every context's vertex array is marked dirty and the local boxes are computed
        again from the new mesh.

        :param data: New packed mesh array.
        :type data: numpy.ndarray

        :param count: Its vertex count, see
                      :meth:`VBOHandlerBase._normalize_vertex_count`.
        :type count: int
        """

        self._data = data
        self._vert_count = self._normalize_vertex_count(count, len(data))

        self._create_vbo(data, self._vbo)

        for ctx_id in list(self._dirty_vaos.keys())[:]:
            self._dirty_vaos[ctx_id] = True

        self.local_aabb = self._compute_local_aabb()
        self.local_obb = self._compute_local_obb()

    @_check_types.do
    def _rebuild(self) -> None:
        """
        Set the attribute offsets of a dirty vertex array again.

        A context that has no vertex array yet gets one first.

        :raises RuntimeError: If no context is current.
        """

        ctx = self.ctx
        ctx_id = id(ctx)

        if ctx_id not in self._dirty_vaos:
            self.acquire()

        if not self._dirty_vaos[ctx_id]:
            return

        (buffer_id, pos_offset,
         smooth_offset, face_offset) = self._attribute_offsets()

        vao = self._vaos[ctx_id]

        GL.glBindVertexArray(vao)

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, buffer_id)

        GL.glEnableVertexAttribArray(0)
        GL.glVertexAttribPointer(0, 3, GL.GL_FLOAT, GL.GL_FALSE, 0,
                                 ctypes.c_void_p(pos_offset))

        GL.glEnableVertexAttribArray(1)
        GL.glVertexAttribPointer(1, 3, GL.GL_FLOAT, GL.GL_FALSE, 0,
                                 ctypes.c_void_p(smooth_offset))

        GL.glEnableVertexAttribArray(2)
        GL.glVertexAttribPointer(2, 3, GL.GL_FLOAT, GL.GL_FALSE, 0,
                                 ctypes.c_void_p(face_offset))

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        GL.glBindVertexArray(0)

        self._dirty_vaos[ctx_id] = False

    @property
    @_check_types.do
    def is_dirty(self) -> bool:
        """
        Whether the current context's vertex array is out of date.

        :returns: ``True`` if it is dirty, or the context has never had one.
        :rtype: bool

        :raises RuntimeError: If no context is current.
        """

        ctx = self.ctx

        ctx_id = id(ctx)
        return self._dirty_vaos.get(ctx_id, True)

    @_check_types.do
    def render(self, program: _Union["_shader_program.FacesProgram", "_shader_program.EdgesProgram", "_shader_program.VerticesProgram", "_shader_program.InkProgram"],
               position: _point.Point, angle: _angle.Angle, scale: _point.Point,
               smooth: bool | None) -> None:
        """
        :meth:`VBOHandlerBase.render`, bringing a dirty vertex array up to date first.

        :param program: Shader program to set the uniforms on, already in use.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram` |
                       :class:`~harness_designer.gl.shaders.program.EdgesProgram` |
                       :class:`~harness_designer.gl.shaders.program.VerticesProgram`

        :param position: Position of the mesh.
        :type position: :class:`~harness_designer.geometry.point.Point`

        :param angle: Orientation of the mesh.
        :type angle: :class:`~harness_designer.geometry.angle.angle.Angle`

        :param scale: Scale of the mesh per axis.
        :type scale: :class:`~harness_designer.geometry.point.Point`

        :param smooth: ``True`` for smooth normals, ``False`` for flat ones, ``None``
                       to leave ``normalMode`` alone.
        :type smooth: bool | None
        """

        with _vbo_lock.VBO_LOCK.read():
            self._rebuild()

            super().render(program, position, angle, scale, smooth)

    @_check_types.do
    def render_raw(self, program: _Union["_shader_program.FacesProgram", "_shader_program.EdgesProgram", "_shader_program.VerticesProgram", "_shader_program.InkProgram"],
                   position: tuple[float, float, float], rotation: list[float], scale: tuple[float, float, float],
                   smooth: bool | None, first: int = 0, count: int | None = None) -> None:
        """
        :meth:`VBOHandlerBase.render_raw`, rebuilding a dirty vertex array first.

        :param program: Shader program to set the uniforms on, already in use.
        :type program: :class:`~harness_designer.gl.shaders.program.FacesProgram` |
                       :class:`~harness_designer.gl.shaders.program.EdgesProgram` |
                       :class:`~harness_designer.gl.shaders.program.VerticesProgram`

        :param position: Position ``(x, y, z)``.
        :type position: tuple[float, float, float]

        :param rotation: Rotation quaternion ``[w, x, y, z]``.
        :type rotation: list[float]

        :param scale: Scale ``(x, y, z)``.
        :type scale: tuple[float, float, float]

        :param smooth: As in :meth:`VBOHandlerBase.render`.
        :type smooth: bool | None

        :param first: First vertex to draw.
        :type first: int

        :param count: Number of vertices to draw; ``None`` draws to the end.
        :type count: int | None
        """

        with _vbo_lock.VBO_LOCK.read():
            self._rebuild()

            super().render_raw(program, position, rotation, scale, smooth, first, count)


class PooledVBOHandler(VBOHandlerBase, _arena_buffer.ArenaPoolBase, metaclass=VBOSingleton):
    """
    A mesh shared by every object that asks for the same id.

    :class:`VBOSingleton` returns one handler per id. A model
    (``VBO_TYPE_MODEL``) is sub-allocated from a :class:`_MeshArena`; a primitive
    (``VBO_TYPE_PRIMITIVE``) has a buffer of its own.

    Model arenas come in two tiers. A model with fewer than
    ``MODEL_TIER_LONG_REFS`` users lives in a short-term arena, one with more in a
    long-term arena. The moving is done at idle time by the maintenance pass of
    :class:`~harness_designer.gl.arena_buffer.ArenaPoolBase`, whose hooks this
    class fills in. The arenas are class-level state shared by all handlers.
    """

    _model_arenas: list[_MeshArena] = []

    @_check_types.do
    def __init__(self, id_: str, data: np.ndarray | None = None,
                 count: int = 0,
                 aabb: np.ndarray | None = None,
                 obb: np.ndarray | None = None,
                 *, endpoint: _point.Point | None = None,
                 arena_kind: int = VBO_TYPE_MODEL):
        """
        Keep the mesh and put it on the GPU.

        A new model always starts in a short-term arena; a primitive gets its own
        buffer. Do not call this for an existing id, :class:`VBOSingleton` handles
        that.

        :param id_: Id of the model or primitive; also the arena allocation key.
        :type id_: str

        :param data: Packed mesh array. Required despite the default.
        :type data: numpy.ndarray | None

        :param count: Vertex count, see
                      :meth:`VBOHandlerBase._normalize_vertex_count`.
        :type count: int

        :param aabb: Local axis-aligned box; computed from the mesh if ``None``.
        :type aabb: numpy.ndarray | None

        :param obb: Local oriented box; computed if ``None``.
        :type obb: numpy.ndarray | None

        :param endpoint: Stored on the handler as ``endpoint``.
        :type endpoint: :class:`~harness_designer.geometry.point.Point` | None

        :param arena_kind: ``VBO_TYPE_PRIMITIVE`` or ``VBO_TYPE_MODEL``.
        :type arena_kind: int
        """

        super().__init__(data, count, aabb, obb, endpoint=endpoint)

        self.id = id_
        self._arena_kind = arena_kind
        self._ref_count = 0

        self._model_arena: _MeshArena | None = None

        if self._arena_kind == VBO_TYPE_MODEL:
            arena = self._allocate_model_arena(self.id, self._vert_count)

            arena.upload(self.id, self._data)

            self._model_arena = arena
        else:
            self._vbo = self._create_vbo(self._data)

    @staticmethod
    @_check_types.do
    def _format_arena_metrics(title: str, metrics: dict) -> str:
        """
        Format an arena's metrics as an indented block for the debug log.

        :param title: First line of the block.
        :type title: str

        :param metrics: As returned by the arena's ``debug_metrics``.
        :type metrics: dict

        :returns: The block, lines joined with newlines.
        :rtype: str
        """

        res = [title,
               f"  buffer_id: {metrics['buffer_id']}",
               f"  tier: {metrics['tier']} locked: {metrics['locked']}",
               f"  capacity_vertices: {metrics['capacity_vertices']}",
               f"  used_vertices: {metrics['used_vertices']}",
               f"  free_vertices: {metrics['free_vertices']}",
               f"  allocation_count: {metrics['allocation_count']}",
               f"  free_range_count: {metrics['free_range_count']}",
               f"  largest_free_range: {metrics['largest_free_range']}",
               f"  fragmentation: {metrics['fragmentation']:.4f}",
               f"  free_ranges: {metrics['free_ranges']}"]

        return '\n'.join(res)

    @classmethod
    @_check_types.do
    def _debug_print_new_buffer_allocation(cls, requested_vertices: int) -> None:
        """
        Log the state of every arena just before another one is created.

        Does nothing unless debug logging is on.

        :param requested_vertices: Size of the model that did not fit.
        :type requested_vertices: int
        """

        if not cls._is_vbo_debug_enabled():
            return

        lines = ['[VBO] allocating new model arena',
                 f'  requested_vertices: {requested_vertices}',
                 f'  existing_buffers: {len(cls._model_arenas)}']

        for index, arena in enumerate(cls._model_arenas):
            metrics = arena.debug_metrics()
            lines.append(
                cls._format_arena_metrics(f'  arena[{index}]', metrics))

        cls._log_debug('\n'.join(lines))

    @classmethod
    @_check_types.do
    def _debug_print_compaction(cls, before: dict, after: dict) -> None:
        """
        Log the metrics of an arena before and after it was compacted.

        Does nothing unless debug logging is on.

        :param before: Metrics before compaction.
        :type before: dict

        :param after: Metrics after compaction.
        :type after: dict
        """

        if not cls._is_vbo_debug_enabled():
            return

        lines = ['[VBO] compacted arena',
                 f"  buffer_before: {before['buffer_id']}",
                 f"  buffer_after: {after['buffer_id']}",
                 cls._format_arena_metrics('  before', before),
                 cls._format_arena_metrics('  after', after)]

        cls._log_debug('\n'.join(lines))

    @classmethod
    @_check_types.do
    def _allocate_model_arena(cls, key: str, vertex_count: int) -> _MeshArena:
        """
        Allocate space for a model in an arena, making an arena if needed.

        An existing allocation for *key* is returned as it is. Otherwise the model goes
        into the first short-term arena with room, then into a short-term arena that
        has room after being compacted (the fallback for when the idle-time
        maintenance has not run), and finally into a new short-term arena of at least
        the model's size.

        :param key: Allocation key, the id of the model.
        :type key: str

        :param vertex_count: Number of vertices to allocate.
        :type vertex_count: int

        :returns: The arena that holds the allocation.
        :rtype: :class:`_MeshArena`

        :raises ValueError: If *vertex_count* is not greater than 0.
        """

        needed = int(vertex_count)
        if needed <= 0:
            raise ValueError('vertex_count must be > 0')

        for arena in cls._model_arenas:
            if arena.get_allocation(key) is not None:
                return arena

        for arena in cls._model_arenas:
            if arena.tier == _arena_pool.TIER_SHORT and arena.can_fit(needed):
                arena.allocate(key, needed)
                return arena

        for arena in cls._model_arenas:
            if arena.tier != _arena_pool.TIER_SHORT:
                continue

            if arena.should_compact(MODEL_ARENA_FRAGMENTATION_THRESHOLD, MODEL_ARENA_MIN_FREE_VERTICES, needed):
                before = arena.debug_metrics()

                if arena.compact():
                    after = arena.debug_metrics()
                    cls._debug_print_compaction(before, after)

                    # the models moved whether or not the new one fits now
                    cls._clear_model_vaos_for_arena(arena)

                    if arena.can_fit(needed):
                        arena.allocate(key, needed)
                        return arena

        cls._debug_print_new_buffer_allocation(needed)

        capacity = max(MODEL_ARENA_SHORT_CAPACITY_VERTICES, needed)
        arena = _MeshArena(capacity, _arena_pool.TIER_SHORT)
        cls._model_arenas.append(arena)

        if cls._is_vbo_debug_enabled():
            msg = ['[VBO] created model arena',
                   f'  buffer_id: {arena.buffer}',
                   f'  capacity_vertices: {capacity}',
                   f'  total_buffers: {len(cls._model_arenas)}',
                   f'  allocation_key: {key}',
                   f'  requested_vertices: {needed}']

            cls._log_debug('\n'.join(msg))

        arena.allocate(key, needed)
        return arena

    @classmethod
    @_check_types.do
    def _clear_model_vaos_for_arena(cls, arena: _MeshArena) -> None:
        """
        Drop the vertex arrays of every live model held in an arena.

        Used after the arena's buffer or offsets changed.

        :param arena: The arena whose models need new vertex arrays.
        :type arena: :class:`_MeshArena`
        """

        with VBOSingleton._instances_lock:  # NOQA
            refs = list(VBOSingleton._instances.values())  # NOQA
        for ref in refs:
            instance = ref()
            if instance is None or instance._arena_kind != VBO_TYPE_MODEL:  # NOQA
                continue

            if instance._model_arena is arena:  # NOQA
                instance._clear_vaos()  # NOQA

    @_check_types.do
    def _attribute_offsets(self) -> tuple[int, int, int, int]:
        """
        Say where the mesh lives: its arena allocation or its own buffer.

        :returns: ``(buffer id, position offset, smooth normal offset, face normal
                  offset)``, the offsets in bytes.
        :rtype: tuple[int, int, int, int]

        :raises RuntimeError: If a model has no arena allocation.
        """

        count = self._vert_count

        if self._arena_kind == VBO_TYPE_MODEL:
            arena = self._model_arena
            if arena is None:
                raise RuntimeError('model arena allocation is missing')

            alloc = arena.get_allocation(self.id)
            if alloc is None:
                raise RuntimeError('model arena allocation is missing')

            buffer_id = arena.buffer
            base = alloc.start * VERTEX_STRIDE_BYTES
        else:
            buffer_id = self._vbo
            base = 0

        block_size = count * 3 * _FLOAT_SIZE

        return int(buffer_id), int(base), int(base + block_size), int(base + 2 * block_size)

    @_vbo_lock.writes
    @_check_types.do
    def update(self, data: np.ndarray, count: int) -> None:
        """
        Replace the mesh, for every object that shares the handler.

        A model whose vertex count changed is freed and allocated again, loses its
        vertex arrays, and a maintenance pass is requested. A primitive is rewritten in
        place, or given a new buffer if it grew. The local boxes are computed again
        from the new mesh.

        :param data: New packed mesh array.
        :type data: numpy.ndarray

        :param count: Its vertex count, see
                      :meth:`VBOHandlerBase._normalize_vertex_count`.
        :type count: int

        :raises RuntimeError: If a model has no arena allocation.
        """

        new_vert_count = self._normalize_vertex_count(count, len(data))

        if self._arena_kind == VBO_TYPE_MODEL:
            arena = self._model_arena

            if arena is None:
                raise RuntimeError('model arena allocation is missing')

            alloc = arena.get_allocation(self.id)
            if alloc is None:
                raise RuntimeError('model arena allocation is missing')

            if new_vert_count != alloc.count:
                # Vertex count changed — free old slot and re-allocate.
                arena.free(self.id)
                arena = self._allocate_model_arena(self.id, new_vert_count)
                self._model_arena = arena
                self._clear_vaos()

                if self._ref_count >= MODEL_TIER_LONG_REFS:
                    PooledVBOHandler._dirty = True

                PooledVBOHandler._request_maintenance()

            self._data = data
            self._vert_count = new_vert_count
            arena.upload(self.id, data)
            self.local_aabb = self._compute_local_aabb()
            self.local_obb = self._compute_local_obb()
            return

        old_vert_count = self._vert_count
        self._data = data
        self._vert_count = new_vert_count

        if new_vert_count > old_vert_count:
            # This buffer was allocated GL_STATIC_DRAW at exactly the old
            # vertex count -- no headroom to grow into. glBufferSubData
            # writing past that allocated size is invalid, so a growth
            # requires a full reallocation (a fresh glBufferData call),
            # not a sub-range write. Existing VAOs bind directly to the
            # old buffer id, so they must be cleared and re-acquired
            # against the new one.
            self._release_vbo(self._vbo)
            self._vbo = self._create_vbo(data)
            self._clear_vaos()
        else:
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._vbo)
            GL.glBufferSubData(GL.GL_ARRAY_BUFFER, 0, data.nbytes, data)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

        self.local_aabb = self._compute_local_aabb()
        self.local_obb = self._compute_local_obb()

    @property
    @_check_types.do
    def ref_count(self) -> int:
        """
        How many objects use this model.

        Use ``vbo.ref_count += 1`` when an object takes it and ``-= 1`` when it lets
        go. A model with ``MODEL_TIER_LONG_REFS`` or more users belongs in a long-term
        arena, fewer in a short-term one; crossing that boundary asks for a maintenance
        pass (which does the moving later, at idle time). Main thread only: ``+=`` is a
        read and a write.

        :returns: The number of users.
        :rtype: int
        """

        return self._ref_count

    @ref_count.setter
    @_check_types.do
    def ref_count(self, value: int) -> None:
        """
        Set the number of users.

        Only a model (arena) handler counts; for any other handler this does nothing.
        A value below 0 is logged and treated as 0.

        :param value: The new number of users.
        :type value: int
        """

        if self._arena_kind != VBO_TYPE_MODEL:
            return

        new_count = int(value)
        if new_count < 0:
            _logger.warning(f'[VBO] the user count of model {self.id} went below 0 ({new_count}), reset to 0')
            new_count = 0

        crossed = (self._ref_count >= MODEL_TIER_LONG_REFS) != (new_count >= MODEL_TIER_LONG_REFS)
        self._ref_count = new_count

        if crossed:
            PooledVBOHandler._dirty = True
            PooledVBOHandler._request_maintenance()

    # ---- arena_buffer.ArenaPoolBase hooks (the scheduling and the replay of a plan are its) ----

    @classmethod
    @_check_types.do
    def _pool_arenas(cls) -> list[_arena_buffer.BufferArena]:
        """
        Pool hook: the list of model arenas.

        :returns: The list itself, which plan steps add to and remove from.
        :rtype: list[:class:`~harness_designer.gl.arena_buffer.BufferArena`]
        """

        return cls._model_arenas

    @classmethod
    @_check_types.do
    def _compact_threshold(cls) -> float:
        """
        Pool hook: fragmentation ratio at which an arena is compacted.

        :returns: ``MODEL_ARENA_FRAGMENTATION_THRESHOLD``.
        :rtype: float
        """

        return MODEL_ARENA_FRAGMENTATION_THRESHOLD

    @classmethod
    @_check_types.do
    def _compact_min_free(cls) -> int:
        """
        Pool hook: free vertices needed before compacting is worth it.

        :returns: ``MODEL_ARENA_MIN_FREE_VERTICES``.
        :rtype: int
        """

        return MODEL_ARENA_MIN_FREE_VERTICES

    @classmethod
    @_check_types.do
    def _long_capacity(cls) -> int:
        """
        Pool hook: size of a long-term arena.

        :returns: Capacity in vertices.
        :rtype: int
        """

        return MODEL_ARENA_CAPACITY_VERTICES

    @classmethod
    @_check_types.do
    def _short_capacity(cls) -> int:
        """
        Pool hook: size of a short-term arena.

        :returns: Capacity in vertices.
        :rtype: int
        """

        return MODEL_ARENA_SHORT_CAPACITY_VERTICES

    @classmethod
    @_check_types.do
    def _desired_tiers(cls) -> dict[str, int]:
        """
        Pool hook: the tier each allocation should be in, from its user count.

        A model whose handler is already gone, but whose allocation has not been freed
        yet, keeps the tier of the arena it is in.

        :returns: Allocation key to ``TIER_SHORT`` or ``TIER_LONG``.
        :rtype: dict[str, int]
        """

        desired: dict[str, int] = {}

        for arena in cls._model_arenas:
            for key in arena.keys():
                handler = cls.get(key)

                if handler is None:
                    # its last reference is already gone and the callback that frees the allocation has not run yet
                    desired[key] = arena.tier
                elif handler.ref_count >= MODEL_TIER_LONG_REFS:
                    desired[key] = _arena_pool.TIER_LONG
                else:
                    desired[key] = _arena_pool.TIER_SHORT

        return desired

    @classmethod
    @_check_types.do
    def _make_arena(cls, op: _arena_pool.ArenaOp) -> _arena_buffer.BufferArena:
        """
        Pool hook: build the arena a ``create`` step of a plan names.

        :param op: The step, giving capacity, tier and uid.
        :type op: :class:`~harness_designer.gl.arena_pool.ArenaOp`

        :returns: The new arena.
        :rtype: :class:`~harness_designer.gl.arena_buffer.BufferArena`
        """

        return _MeshArena(op.capacity, op.tier, op.uid)

    @classmethod
    @_check_types.do
    def _executed(cls, moved: list[tuple[str, _arena_buffer.BufferArena]], rebuilt: list[_arena_buffer.BufferArena]) -> None:
        """
        Pool hook: point the handlers at what the replayed plan changed.

        A vertex array holds the buffer id and the offset of its model, so every model
        that moved, and every model in an arena that was rebuilt, needs a new one
        (made the next time it is drawn). ``glFlush`` makes the copies visible to the
        other canvases' contexts.

        :param moved: ``(model id, arena it is in now)`` pairs.
        :type moved: list[tuple[str, :class:`~harness_designer.gl.arena_buffer.BufferArena`]]

        :param rebuilt: Arenas whose buffer or offsets changed.
        :type rebuilt: list[:class:`~harness_designer.gl.arena_buffer.BufferArena`]
        """

        # A VAO holds the buffer id and the offset of its model, so every model that moved, and every model in an arena that
        # was rebuilt, needs a new one (render() makes it the next time the model is drawn).
        for key, target in moved:
            handler = cls.get(key)

            if handler is not None:
                handler._model_arena = target  # NOQA
                handler._clear_vaos()  # NOQA

        for arena in rebuilt:
            cls._clear_model_vaos_for_arena(arena)

        # the other canvases share these buffers; make the copies visible to their contexts
        GL.glFlush()

    @classmethod
    @_check_types.do
    def _log_pass(cls, ops: list[_arena_pool.ArenaOp], before: list, after: list) -> None:
        """
        Pool hook: log what a maintenance pass did and the arenas it left.

        Does nothing unless debug logging is on.

        :param ops: The steps that were carried out.
        :type ops: list[:class:`~harness_designer.gl.arena_pool.ArenaOp`]

        :param before: ``debug_metrics`` of every arena before the pass.
        :type before: list

        :param after: ``debug_metrics`` of every arena after the pass.
        :type after: list
        """

        if not cls._is_vbo_debug_enabled():
            return

        steps: dict[str, int] = {}
        for op in ops:
            steps[op.kind] = steps.get(op.kind, 0) + 1

        capacity_before = sum(metrics['capacity_vertices'] for metrics in before)
        capacity_after = sum(metrics['capacity_vertices'] for metrics in after)
        freed = (capacity_before - capacity_after) * VERTEX_STRIDE_BYTES / 1048576.0

        lines = ['[VBO] model arena maintenance',
                 '  steps: ' + ', '.join(f'{kind} x{count}' for kind, count in steps.items()),
                 f'  capacity: {capacity_before} -> {capacity_after} vertices ({freed:.1f} MiB freed)']

        for index, metrics in enumerate(after):
            lines.append(cls._format_arena_metrics(f'  arena[{index}]', metrics))

        cls._log_debug('\n'.join(lines))

    @classmethod
    @_check_types.do
    def release_model_allocation(cls, key: str) -> None:
        """
        Free a model's arena slot and request a maintenance pass.

        This is bookkeeping only and does not take ``VBO_LOCK``, as a weak reference
        callback can run it in the middle of a draw. An unknown key is ignored.

        :param key: Id of the model.
        :type key: str
        """

        # found and freed under one hold: a maintenance pass moves models between arenas and drops arenas
        with _arena_pool.LOCK.write():
            for arena in cls._model_arenas:
                if arena.get_allocation(key) is None:
                    continue

                arena.free(key)
                break
            else:
                return

        cls._request_maintenance()

    @classmethod
    @_vbo_lock.writes
    @_check_types.do
    def evict(cls, key: str) -> None:
        """
        Remove a key from the singleton cache and free its arena slot.

        Call this before re-creating a handler with the same key but different data.
        Safe to call even if the key is not present. Primitives are not removed.

        :param key: Id of the model.
        :type key: str
        """

        cls.release_model_allocation(key)

        # The plain key, and -- if it was mid-replacement -- both halves of the pair.
        for stored in (key, key + _NEW, key + _OLD):
            with VBOSingleton._instances_lock:  # NOQA
                ref = VBOSingleton._instances.pop(stored, None)  # NOQA
                VBOSingleton._retired.discard(stored)  # NOQA
                VBOSingleton._replacements.discard(stored)  # NOQA

            if ref is not None:
                instance = ref()
                if instance is not None:
                    instance._clear_vaos()  # NOQA
                    instance._model_arena = None  # NOQA

    @_vbo_lock.writes
    @_check_types.do
    def release(self) -> None:
        """
        Delete the current context's vertex array for this mesh.

        A primitive's buffer is deleted too once no vertex array is left; a model's
        arena slot is kept.

        :raises RuntimeError: If no context is current.
        """

        super().release()

        if self._vaos:
            return

        if self._arena_kind != VBO_TYPE_MODEL:
            self._release_vbo(self._vbo)
            self._vbo = None

    @classmethod
    @_check_types.do
    def _create_vbo(cls, data: np.ndarray) -> int:
        """
        Upload a mesh to a new buffer with ``GL_STATIC_DRAW``.

        :param data: Packed mesh array.
        :type data: numpy.ndarray

        :returns: The buffer id.
        :rtype: int

        :raises RuntimeError: If OpenGL reports an error; the buffer is deleted.
        """

        vbo = GL.glGenBuffers(1)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo)

        # with error checking off an error from an earlier call is still waiting: take it, so the check below is
        # about this call alone
        GL.glGetError()

        GL.glBufferData(GL.GL_ARRAY_BUFFER, data.nbytes, data, GL.GL_STATIC_DRAW)

        err = GL.glGetError()
        if err != GL.GL_NO_ERROR:
            cls._release_vbo(vbo)

            raise RuntimeError(f"OpenGL error creating mesh buffer: {err}")

        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)

        return vbo


@_check_types.do
def create_model_vbo(model: "_model3d.Model3D") -> _Union["PooledVBOHandler", None]:
    """
    Create or return the shared arena-backed handler of a model record.

    An existing handler whose mesh length differs from the cached file is updated.

    :param model: The model record.
    :type model: :class:`~harness_designer.database.global_db.model3d.Model3D`

    :returns: The handler, or ``None`` if there is no model, or it has no UUID or
              no cached mesh.
    :rtype: :class:`PooledVBOHandler` | None
    """

    if model is None:
        return None

    uuid = model.uuid
    if not uuid:
        return None

    data_path = model.data_path
    if data_path is None:
        return None

    packed = _utils.load_hdm(data_path, mmap_mode='r')

    if uuid in PooledVBOHandler:
        vbo = PooledVBOHandler(uuid)
        if len(packed) != len(vbo.data):
            vbo.update(packed, len(packed))
        return vbo

    return PooledVBOHandler(uuid, packed, len(packed),
                            aabb=model.aabb,
                            obb=model.obb,
                            arena_kind=VBO_TYPE_MODEL)
