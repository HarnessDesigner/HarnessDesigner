# © 2025-2026 Kevin G. Schlosser

"""
The record of a detected cavity and the placeholder panel below the preview tree.
"""

import numpy as np
from PySide6 import QtCore
from PySide6 import QtWidgets
from dataclasses import dataclass
from .... import check_types as _check_types


@dataclass
class AnalysisItem:
    """
    One detected or drawn cavity that has not been accepted yet.

    * name: Cavity name.
    * kind: ``'circle'`` or ``'rect'``.
    * params: ``center``, ``normal``, ``u`` and ``v``, plus ``radius`` or
              ``half_w`` and ``half_h``.
    * d_start: Start of the cavity's extent along the normal.
    * d_end: End of the cavity's extent along the normal.
    * verts: ``(3N, 3)`` float32 triangle soup for the 3D overlay.
    * wire_surf_si: Index into ``picker.surfaces`` of the matched wire surface, -1
                    when there is none.
    * term_surf_si: Index into ``picker.surfaces`` of the terminal surface, -1
                    when there is none.
    * is_manual: ``True`` if hand drawn on a single-plane housing.
    * wire_surf_indices: The whole coplanar surface group *wire_surf_si* was picked
                         from (it may cover several disconnected mesh islands on
                         the same plane). Saved to ``Cavity.wire_surf_indices`` so
                         ``match_cavity_surfaces()`` can skip its bounding box
                         nearest neighbour heuristic on later loads. Empty for
                         manual (synthetic marker) cavities.
    * term_surf_indices: The same for the terminal surface, saved to
                         ``Cavity.terminal_surf_indices``.
    * wire_is_shared: ``True`` when the wire surface is shared with another cavity
                      of the same analysis run (no distinguishable wire side mesh
                      geometry per cavity). Committed as
                      ``Cavity.render_wire_marker`` so ``match_cavity_surfaces()``
                      renders and click tests a synthetic wire side marker from
                      this cavity's own bounding box back face instead of the
                      shared real surface.
    """

    name: str
    kind: str        # 'circle' or 'rect'
    params: dict     # center, normal, u, v, plus radius / half_w, half_h
    d_start: float
    d_end: float
    verts: np.ndarray   # (3N, 3) float32 — triangle soup for the 3D overlay
    wire_surf_si: int = -1   # index into picker.surfaces for the matched wire surface
    term_surf_si: int = -1   # index into picker.surfaces for this terminal surface
    is_manual: bool = False  # True if hand-drawn on a single-plane housing
    # Full coplanar surface-index groups wire_surf_si/term_surf_si were
    # picked from (may cover several disconnected mesh islands on the same
    # plane). Persisted to Cavity.wire_surf_indices/terminal_surf_indices so
    # match_cavity_surfaces() can skip its OBB nearest-neighbor heuristic on
    # later loads. Empty for manual (synthetic-marker) cavities.
    wire_surf_indices: list[int] | None = None
    term_surf_indices: list[int] | None = None
    # True when wire_surf_si is shared with another cavity in this same
    # analysis run (no distinguishable per-cavity wire-side mesh geometry).
    # Committed as Cavity.render_wire_marker so match_cavity_surfaces()
    # renders/click-tests a synthetic wire-side marker from this cavity's
    # own OBB back face instead of the shared real surface.
    wire_is_shared: bool = False

    @_check_types.do
    def __post_init__(self) -> None:
        """
        Fill in missing surface index lists from the single surface indices.
        """

        if self.wire_surf_indices is None:
            self.wire_surf_indices = [self.wire_surf_si] if self.wire_surf_si >= 0 else []
        if self.term_surf_indices is None:
            self.term_surf_indices = [self.term_surf_si] if self.term_surf_si >= 0 else []

    @property
    @_check_types.do
    def radius(self) -> float:
        """
        Radius of a round cavity.

        :returns: The ``radius`` parameter, 0.0 when there is none.
        :rtype: float
        """

        return float(self.params.get('radius', 0.0))

    @property
    @_check_types.do
    def half_w(self) -> float:
        """
        Half width of a rectangular cavity.

        :returns: The ``half_w`` parameter, 0.0 when there is none.
        :rtype: float
        """

        return float(self.params.get('half_w', 0.0))

    @property
    @_check_types.do
    def half_h(self) -> float:
        """
        Half height of a rectangular cavity.

        :returns: The ``half_h`` parameter, 0.0 when there is none.
        :rtype: float
        """

        return float(self.params.get('half_h', 0.0))


class EditPanel(QtWidgets.QWidget):
    """
    An empty, disabled placeholder widget below the cavity preview tree.

    No fields remain here -- name, shape, radius, half width, half height and
    length were all removed as inline editable. It is kept because
    housing_editor.py still parents a widget at this spot; ``itemChanged`` never
    fires.
    """

    itemChanged: QtCore.SignalInstance = QtCore.Signal()

    @_check_types.do
    def __init__(self, parent: QtWidgets.QWidget | None = None):
        """
        Create the empty, disabled panel.

        :param parent: Parent widget.
        :type parent: QtWidgets.QWidget | None
        """

        super().__init__(parent)
        self._item: AnalysisItem | None = None

        QtWidgets.QFormLayout(self)
        self.setEnabled(False)

    @_check_types.do
    def load(self, item: AnalysisItem | None) -> None:
        """
        Remember the selected item and enable the panel when there is one.

        :param item: The selected item.
        :type item: :class:`AnalysisItem` | None
        """

        self._item = item
        self.setEnabled(item is not None)
