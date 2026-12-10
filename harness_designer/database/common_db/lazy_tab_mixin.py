# © 2025-2026 Kevin G. Schlosser

"""
Fill the tabs of a database editor only when they are first shown.
"""

from typing import TYPE_CHECKING, Union as _Union

from PySide6 import QtCore


from ... import check_types as _check_types


if TYPE_CHECKING:
    from ..global_db import bases as _glb_bases
    from ..project_db import pjt_bases as _pjt_bases


class LazyTabMixin:
    """
    Defer per-tab database queries until the tab is first shown.

    Mix it in after :class:`PySide6.QtWidgets.QTabWidget`. Call
    :meth:`_init_lazy_tabs` at the end of ``__init__`` and
    :meth:`_lazy_set_obj` from ``set_obj``. A subclass implements
    :meth:`_load_tab` and marks the tab loaded in ``_tab_loaded``.

    Public attributes:

    * currentChanged: The tab widget's signal.
    * db_obj: The object being shown.
    """

    currentChanged: QtCore.SignalInstance | None = None

    def count(self):
        """
        Number of tabs; provided by the tab widget this is mixed into.

        :returns: The number of tabs.
        :rtype: int

        :raises NotImplementedError: No tab widget supplies the method.
        """

        raise NotImplementedError

    def currentIndex(self):
        """
        Index of the shown tab; provided by the tab widget this is mixed into.

        :returns: The index.
        :rtype: int

        :raises NotImplementedError: No tab widget supplies the method.
        """

        raise NotImplementedError

    @_check_types.do
    def _init_lazy_tabs(self) -> None:
        """
        Start with nothing loaded and watch for tab changes.
        """

        self._tab_loaded = []
        self.currentChanged.connect(self._on_tab_changed)

    @_check_types.do
    def _lazy_set_obj(
        self, db_obj: _Union["_glb_bases.EntryBase", "_pjt_bases.PJTEntryBase", None]
    ) -> None:
        """
        Show a new object, filling only the visible tab now.

        :param db_obj: The database object to show, or None to clear the editor.
        :type db_obj:  :class:`~harness_designer.database.global_db.bases.EntryBase` |
                       :class:`~harness_designer.database.project_db.pjt_bases.PJTEntryBase` |
                       None
        """

        self.db_obj = db_obj
        self._tab_loaded = [False] * self.count()
        self._load_tab(self.currentIndex())

    @_check_types.do
    def _on_tab_changed(self, index: int) -> None:
        """
        Fill a tab the first time it is shown.

        :param index: Index of the tab shown.
        :type index:  int
        """

        if not self._tab_loaded[index]:
            self._load_tab(index)

    @_check_types.do
    def _load_tab(self, index: int) -> None:
        """
        Fill the controls of one tab; implemented by the subclass.

        :param index: Index of the tab.
        :type index:  int

        :raises NotImplementedError: The subclass does not implement it.
        """

        raise NotImplementedError
