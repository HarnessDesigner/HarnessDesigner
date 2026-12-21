# © 2025-2026 Kevin G. Schlosser

"""
Deferred orphan point cleanup for the project database.

**Why deferred**

During editing, drag-and-drop operations repoint objects from one point to
another. A point that appears temporarily unreferenced between two related
operations should not be deleted prematurely. Running an orphan check after
every single operation is also expensive at precisely the moment the user is
actively interacting with the UI.

Cleanup is meant to run at three moments:

1. Idle time: :meth:`ProjectCleanup.process_chunk` called from an idle timer in
   small batches while the user is not interacting.
2. Application exit: a full pass when the main window closes.
3. On user request: a full pass from a Tools menu action.

:meth:`ProjectCleanup.process_chunk` is the only entry point in this module,
and nothing calls it at present.

**How the candidate reduction works**

A batch of candidate point ids is passed through each project table in turn
using ``PJTTableBase.find_unreferenced_point3d_ids`` or
``find_unreferenced_point2d_ids``.

Such a method returns only the ids that are not found in any of the table's
point reference columns. The surviving set is passed to the next table, so each
table call can only shrink the set. If the set empties before all tables have
been checked the loop exits early. Ids that survive all table checks are
confirmed orphans and are deleted.

No hardcoded column lists are needed here: each table finds its own point
columns by their names (``point3d_id`` / ``point2d_id``), so new tables added to
the schema are covered automatically.

**Cursor design (chunked idle pass)**

The cursor is the highest point id processed in the previous batch, not a row
offset. ``SELECT id FROM pjt_points3d WHERE id > ? ORDER BY id LIMIT ?`` is
safe against deletions mid-scan.
"""

from typing import TYPE_CHECKING

from ... import config as _config
from ... import check_types as _check_types
from .pjt_bases import _project_id_bounds

if TYPE_CHECKING:
    from . import pjt_bases as _pjt_bases
    from ...objects import project as _project


Config = _config.Config

# Sentinel used both as the starting cursor and the "batch complete" marker --
# the nil UUID (16 zero bytes), the same reserved value used as the FK
# not-yet-assigned sentinel throughout the schema. A real generated row id
# can never be this value, since a genuine timestamp component is always > 0.
_CURSOR_START = b'\x00' * 16


# ══════════════════════════════════════════════════════════════════════════════
# ProjectCleanup — chunked idle-time cleanup
# ══════════════════════════════════════════════════════════════════════════════

class ProjectCleanup:
    """
    Per project orphan point cleanup manager.

    It is created in ``Project.__init__`` after the project tables are loaded and
    discarded when the project closes.

    An idle handler is meant to call :meth:`process_chunk`, which handles one batch
    of ``Config.database.maintenance.point_batch_size`` point ids per call. For
    example, with a zero interval ``QTimer``::

        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(0)
        self._idle_timer.timeout.connect(self._on_idle)
        self._idle_timer.start()

        def _on_idle(self):
            if self.project is None:
                return
            if not self.project.cleanup.process_chunk():
                self._idle_timer.stop()

    * project: The project being cleaned.
    """

    @_check_types.do
    def __init__(self, project: "_project.Project"):
        """
        Start a cleanup pass at the beginning of the 3D points.

        The tables that hold 3D point references and those that hold 2D point
        references are collected once here.

        :param project: Open project whose points are to be cleaned.
        :type project: :class:`~harness_designer.objects.project.Project`
        """

        self.project = project
        self._cursor_3d = _CURSOR_START
        self._cursor_2d = _CURSOR_START
        self._phase = '3d'

        self._tables_3d = [table for table in project.ptables.tables if table.has_points3d]
        self._tables_2d = [table for table in project.ptables.tables if table.has_points2d]

    @_check_types.do
    def process_chunk(self) -> bool:
        """
        Process one batch of point ids.

        The 3D points are gone through first, then the 2D points.

        :returns: ``True`` after a 3D batch. ``False`` after a 2D batch; the phase goes
                  back to 3D once the 2D table has been finished.
        :rtype: bool
        """

        # The orphan check reads the database, which does not hold what a gesture has changed and not written yet: a
        # point that a drag has just re-pointed an object to would look unreferenced. Wait for the gesture to end.
        if self.project.ptables.gesture_depth > 0:
            return True

        if self._phase == '3d':
            self._cursor_3d = self._process_batch(
                'pjt_points3d', self._tables_3d, self._cursor_3d)

            if self._cursor_3d == _CURSOR_START:
                self._phase = '2d'

            return True

        if self._phase == '2d':
            self._cursor_2d = self._process_batch(
                'pjt_points2d', self._tables_2d, self._cursor_2d)

            if self._cursor_2d == _CURSOR_START:
                self._phase = '3d'

        return False

    @_check_types.do
    def _process_batch(self, table_name: str, tables: list["_pjt_bases.PJTTableBase"],
                       cursor: int) -> bool:
        """
        Delete the orphans among the next batch of point ids of one table.

        Only ids of the current project are looked at.

        :param table_name: Point table to scan, ``pjt_points3d`` or ``pjt_points2d``.
        :type table_name: str

        :param tables: Project tables whose point references are checked.
        :type tables: list[:class:`~harness_designer.database.project_db.pjt_bases.PJTTableBase`]

        :param cursor: Id after which the batch starts.
        :type cursor: bytes

        :returns: The new cursor: the last id of the batch, or the nil id when the end
                  of the table has been reached.
        :rtype: bytes
        """

        con = self.project.connector
        project_id_low, project_id_high = _project_id_bounds(self.project.project_id)

        # Compare cursor against the actual highest ID in the table.
        # len(rows) < BATCH_SIZE cannot reliably signal end-of-table
        # because deleted rows leave gaps in the ID sequence — there
        # may be rows with higher IDs even when fewer than BATCH_SIZE
        # rows were returned for this range. MAX()/comparison on the id
        # BLOB column works the same way it did on integers, since ids are
        # packed big-endian -- byte-wise ordering matches numeric ordering.
        con.execute(f'SELECT MAX(id) FROM {table_name} WHERE id >= ? AND id <= ?;',
                    (project_id_low, project_id_high))

        result = con.fetchone()
        max_id = result[0] if result and result[0] is not None else _CURSOR_START

        rows = ()
        new_cursor = cursor

        while not rows and new_cursor < max_id:
            con.execute(f'SELECT id FROM {table_name} '
                        f'WHERE id >= ? AND id <= ? AND id > ? ORDER BY id LIMIT ?;',
                        (project_id_low, project_id_high, cursor,
                         Config.database.maintenance.point_batch_size))

            rows = con.fetchall()

            if rows:
                new_cursor = rows[-1][0]

        if not rows:
            return _CURSOR_START

        db_ids = [row[0] for row in rows]

        if '3d' in table_name:
            for table in tables:
                db_ids = table.find_unreferenced_point3d_ids(db_ids)

                if not db_ids:
                    break
        else:
            for table in tables:
                db_ids = table.find_unreferenced_point2d_ids(db_ids)

                if not db_ids:
                    break

        if db_ids:
            self._delete_batch(table_name, db_ids)

        if new_cursor >= max_id:
            return _CURSOR_START

        return new_cursor

    @_check_types.do
    def _delete_batch(self, table_name: str, orphan_ids: list[bytes]) -> None:
        """
        Delete a set of orphaned points through their table.

        Each point is deleted with the row's own ``delete()``, so the cache, the pending
        data and the slot that holds the point all change with it, and the write reaches
        the database the way every other delete does. Only the open project's tables are
        asked, so another project's points in a shared database cannot be touched. An id
        that is not in the table's cache any more (already deleted, or deleted by
        something else since the batch was read) is skipped.

        :param table_name: Point table to delete from.
        :type table_name: str

        :param orphan_ids: Ids of the orphaned points.
        :type orphan_ids: list[bytes]
        """

        ptables = self.project.ptables

        if '3d' in table_name:
            table = ptables.pjt_points3d_table
        else:
            table = ptables.pjt_points2d_table

        # one gesture, so the deletes are one write instead of one per point
        with ptables.gesture():
            for point_id in orphan_ids:
                if point_id not in table:
                    continue

                table[point_id].delete()
