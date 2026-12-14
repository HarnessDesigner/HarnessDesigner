# © 2025-2026 Kevin G. Schlosser

"""Per-chain working state for a peg-board drag.

While a peg-board drag runs, each chain it touches keeps an in-memory
overlay: the ordered waypoints the chain currently has in service. Entries
are either database-backed points (``point_id`` set) or in-memory points
created mid-drag (``point_id`` None, written to the database only when the
drag releases). Waypoints the solver no longer needs are taken out of the
overlay from the chain's anchor end (the end not being moved) and kept in
that chain's store, index 0 = most recently given up. They come back from
there first when the chain needs slack again.

Nothing else touches these structures during a drag, so they are purely
in-memory. The database is written once, when the drag releases (see
``handlers.rope_pull_handler``).
"""

from .. import check_types as _check_types

_STORES: dict[bytes, list] = {}
_OVERLAYS: dict[bytes, list] = {}


@_check_types.do
def for_chain(chain_id: bytes) -> list:
    """
    Return the live store of a chain, creating an empty one if there is none.

    Index 0 of the store is the entry most recently given up.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :returns: The store list itself, not a copy.
    :rtype: list
    """

    return _STORES.setdefault(chain_id, [])


@_check_types.do
def has_state(chain_id: bytes) -> bool:
    """
    Report whether a chain has a live overlay or a non-empty store.

    Asking creates nothing, unlike :func:`for_chain`.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :returns: ``True`` when the chain has drag state.
    :rtype: bool
    """

    return chain_id in _OVERLAYS or bool(_STORES.get(chain_id))


@_check_types.do
def push(chain_id: bytes, entry) -> None:
    """
    Give up an entry from a chain, placing it at index 0 of the store.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :param entry: The waypoint entry given up.
    :type entry: 
    """

    for_chain(chain_id).insert(0, entry)


@_check_types.do
def pop_front(chain_id: bytes) -> object:
    """
    Take the most recently given-up entry of a chain back.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :returns: The entry removed from index 0 of the store.
    :rtype: 

    :raises IndexError: The store is empty.
    """

    return for_chain(chain_id).pop(0)


@_check_types.do
def overlay(chain_id: bytes) -> list | None:
    """
    Return the chain's live overlay: its waypoints in service, in order.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :returns: The overlay list itself, or ``None`` when no drag has touched the
              chain yet.
    :rtype: list | None
    """

    return _OVERLAYS.get(chain_id)


@_check_types.do
def set_overlay(chain_id: bytes, entries: list) -> None:
    """
    Start the drag overlay for a chain.

    The list is kept as is, not copied, and replaces any earlier overlay.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :param entries: The chain's waypoint entries in order.
    :type entries: list
    """

    _OVERLAYS[chain_id] = entries


@_check_types.do
def overlay_chain_ids() -> list[bytes]:
    """
    List the chains that currently have a live drag overlay.

    These are the chains a drag release still has to write (see
    ``handlers.rope_pull_handler.finalize_drag``).

    :returns: Chain ids.
    :rtype: list[bytes]
    """

    return list(_OVERLAYS)


@_check_types.do
def overlay_points(chain_id: bytes) -> list | None:
    """
    Return the overlay's live points in order, for the strand to draw from.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :returns: The ``point`` of every overlay entry, or ``None`` when no drag
              overlay is active for the chain.
    :rtype: list[:class:`~harness_designer.geometry.point.Point`] | None
    """

    entries = _OVERLAYS.get(chain_id)
    if entries is None:
        return None

    return [entry.point for entry in entries]


@_check_types.do
def release(chain_id: bytes) -> list:
    """
    Empty a chain's store and return what it held.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :returns: The entries that were in the store, possibly none.
    :rtype: list
    """

    return _STORES.pop(chain_id, [])


@_check_types.do
def release_overlay(chain_id: bytes) -> list | None:
    """
    End the drag overlay for a chain and return its entries.

    :param chain_id: Database id of the chain.
    :type chain_id: bytes

    :returns: The overlay entries, or ``None`` if there was no overlay.
    :rtype: list | None
    """

    return _OVERLAYS.pop(chain_id, None)
