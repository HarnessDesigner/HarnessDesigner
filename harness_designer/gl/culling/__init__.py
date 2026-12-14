# © 2025-2026 Kevin G. Schlosser

"""
Frustum culling shared by every canvas.

Importing this package replaces it in :data:`sys.modules` with a
:class:`__CullingLoader` instance, so ``culling.cull()`` and
``culling.shutdown()`` read as module level calls while being backed by one
process-wide culling thread pool. The definitions under ``TYPE_CHECKING``
exist only so that type checkers see those two names.
"""

from typing import TYPE_CHECKING

import numpy as np

from . import culling as _culling


class __CullingLoader:
    """
    Stand-in module object that owns the one culling thread pool.

    Canvas updates only ever happen one at a time, so a single pool serves all of
    the canvases; one pool per canvas would only duplicate worker threads.
    """

    def __init__(self):
        """
        Take over the module's place in :data:`sys.modules` and start the pool.

        The module's special attributes are copied onto the instance so that it still
        looks like a normal module.
        """

        import sys

        mod = sys.modules[__name__]

        self.__dict__['__name__'] = __name__
        self.__dict__['__file__'] = mod.__file__
        self.__dict__['__package__'] = mod.__package__
        self.__dict__['__doc__'] = mod.__doc__
        self.__dict__['__loader__'] = mod.__loader__
        self.__dict__['__spec__'] = mod.__spec__
        self.__dict__['__path__'] = mod.__path__
        self.__dict__['___cached__'] = mod.__cached__

        self.__original_module__ = mod

        sys.modules[__name__] = self

        self.__culling__ = _culling.CullingThreadPool()

    def cull(
        self,
        object_data_lists: list[
            list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]],
            list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]],
            list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]],
            list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]]
        ],
        frustum_normals: np.ndarray,
        frustum_distances: np.ndarray,
        camera_pos: np.ndarray
    ) -> list[list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]], list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]], list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]], list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]]]:
        """
        Cull objects against the camera frustum using the shared thread pool.

        :param object_data_lists: Containers of object rows, one container per worker
                                  thread. A row is ``[aabb_min, aabb_max, position,
                                  is_opaque, obj]``.
        :type object_data_lists: list

        :param frustum_normals: Normals of the camera frustum planes.
        :type frustum_normals: numpy.ndarray

        :param frustum_distances: Distances of the camera frustum planes.
        :type frustum_distances: numpy.ndarray

        :param camera_pos: Camera position, used to sort the visible rows.
        :type camera_pos: numpy.ndarray

        :returns: The original rows that passed culling, gathered from all workers.
                  An empty list once the pool has been shut down.
        :rtype: list
        """

        if self.__culling__ is None:
            return []

        return self.__culling__.cull(object_data_lists, frustum_normals,
                                     frustum_distances, camera_pos)

    def shutdown(self) -> None:
        """
        Stop the worker threads of the pool and drop it.

        Calling it again does nothing.
        """

        if self.__culling__ is not None:
            self.__culling__.shutdown()
            self.__culling__ = None


__culling = __CullingLoader()


if TYPE_CHECKING:
    def cull(
        object_data_lists: list[  # NOQA
            list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]],
            list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]],
            list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]],
            list[list[np.ndarray, np.ndarray, np.ndarray, np.ndarray, int]]
        ],
        frustum_normals: np.ndarray,   # NOQA
        frustum_distances: np.ndarray,   # NOQA
        camera_pos: np.ndarray   # NOQA
    ) -> None:
        """
        Type checking stand-in for :meth:`__CullingLoader.cull`.

        :param object_data_lists: Containers of object rows, one per worker thread.
        :type object_data_lists: list

        :param frustum_normals: Normals of the camera frustum planes.
        :type frustum_normals: numpy.ndarray

        :param frustum_distances: Distances of the camera frustum planes.
        :type frustum_distances: numpy.ndarray

        :param camera_pos: Camera position.
        :type camera_pos: numpy.ndarray
        """

        pass


    def shutdown(self) -> None:
        """
        Type checking stand-in for :meth:`__CullingLoader.shutdown`.
        """

        pass


