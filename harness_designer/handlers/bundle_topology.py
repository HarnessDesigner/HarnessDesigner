# © 2025-2026 Kevin G. Schlosser

"""Shared bundle-topology helpers.

Unlike wires, nothing forks a bundle's own row in the new waypoint model:
ordinary bends are just interior waypoints (handlers.bundle_layout_handler),
and a Transition is only a waypoint/branch marker a bundle's trunk end
terminates at -- it never splits a bundle in two. The one operation this
module still provides is the inverse of a wire-to-wire join: when two
independently-placed bundles are dragged together end-to-end, they merge
into a single row instead of staying two, mirroring handlers.wire_handler's
wire-to-wire join and handlers.wire_topology.merge_wires.
"""

from typing import TYPE_CHECKING

from ..objects import bundle as _bundle
from .. import check_types as _check_types


if TYPE_CHECKING:
    from ..objects import project as _project


@_check_types.do
def merge_bundles(
    project: "_project.Project",
    bundle_before: _bundle.Bundle,
    bundle_after: _bundle.Bundle,
) -> _bundle.Bundle:
    """
    Merge two bundles that touch end to end into a single bundle.

    The merged bundle runs from ``bundle_before``'s start to ``bundle_after``'s
    stop and takes the part and name of ``bundle_before``. The two bundles' 3D
    waypoint lists are joined (``bundle_before``'s first), whatever was attached to
    their outer ends (a transition at ``bundle_before``'s start and/or
    ``bundle_after``'s stop) moves to the merged bundle, and both bundles'
    concentric layers (the wires each one covers) move to a single new concentric:
    ``bundle_before``'s layers keep their index and ``bundle_after``'s are offset to
    continue after them. Both original bundles are then deleted.

    :param project: The open project.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param bundle_before: Bundle that supplies the start of the merged bundle.
    :type bundle_before: :class:`~harness_designer.objects.bundle.Bundle`

    :param bundle_after: Bundle that supplies the stop of the merged bundle.
    :type bundle_after: :class:`~harness_designer.objects.bundle.Bundle`

    :returns: The new merged bundle.
    :rtype: :class:`~harness_designer.objects.bundle.Bundle`
    """

    ptables = project.ptables
    mainframe = project.mainframe

    orig = bundle_before.db_obj
    part_id = orig.part_id
    name = orig.name

    start_id_3d = bundle_before.obj3d.start_position.db_id[:-2]
    stop_id_3d = bundle_after.obj3d.stop_position.db_id[:-2]

    before_waypoints3d = bundle_before.db_obj.waypoints3d
    after_waypoints3d = bundle_after.db_obj.waypoints3d

    orig_start_sibling = bundle_before.start_sibling
    orig_stop_sibling = bundle_after.stop_sibling

    merged_db = ptables.pjt_bundles_table.insert(part_id, name, start_id_3d, stop_id_3d)

    paths_table = ptables.pjt_bundle_paths_table
    paths_table.set_route(
        merged_db.db_id, '3d',
        [wp.db_id for wp in before_waypoints3d] + [wp.db_id for wp in after_waypoints3d])

    # The 3D waypoints now belong to the merged bundle; take them out of
    # both originals' lists so their delete() finds nothing of its own to
    # clean up (see PJTBundle.delete's BundleLayout sweep).
    paths_table.set_route(bundle_before.db_obj.db_id, '3d', [])
    paths_table.set_route(bundle_after.db_obj.db_id, '3d', [])

    merged_concentric = ptables.pjt_concentrics_table.insert(merged_db.db_id,
                                                             None)

    if bundle_before.db_obj.concentric:
        before_layers = bundle_before.db_obj.concentric.layers
    else:
        before_layers = []

    if bundle_after.db_obj.concentric:
        after_layers = bundle_after.db_obj.concentric.layers
    else:
        after_layers = []

    for layer in before_layers:
        layer.concentric_id = merged_concentric.db_id

    layer_offset = len(before_layers)
    for i, layer in enumerate(after_layers):
        layer.concentric_id = merged_concentric.db_id
        layer.idx = layer_offset + i

    # deleting a bundle drops what points at it, so hand the route tags and the cables over first
    cable_rows = ptables.pjt_bundle_cables_table

    for old in (bundle_before.db_obj, bundle_after.db_obj):
        for paths in (ptables.pjt_wire_paths_table, ptables.pjt_cable_paths_table):
            for path in paths.for_bundle(old.db_id):
                path.bundle_id = merged_db.db_id

            if old.concentric:
                for path in paths.for_concentric(old.concentric.db_id):
                    path.concentric_id = merged_concentric.db_id

        for row in cable_rows.for_bundle(old.db_id):
            if cable_rows.find(merged_db.db_id, row.cable_id) is None:
                row.bundle_id = merged_db.db_id
            else:
                row.delete()

    merged_obj = _bundle.Bundle(mainframe, merged_db)

    if orig_start_sibling is not None:
        merged_obj.set_sibling(orig_start_sibling, merged_obj.obj3d.start_position)
        orig_start_sibling.replace_bundle(bundle_before, merged_obj)

    if orig_stop_sibling is not None:
        merged_obj.set_sibling(orig_stop_sibling, merged_obj.obj3d.stop_position)
        orig_stop_sibling.replace_bundle(bundle_after, merged_obj)

    project.add_bundle(merged_obj)

    # Waypoints, concentric layers, route tags and cables of both originals
    # have already been re-homed onto merged_db above, so each delete()
    # finds only its now-empty concentric row left to remove.
    for b in (bundle_before, bundle_after):
        if mainframe.get_selected() is b:
            b.set_selected(False)

        b.delete()

    return merged_obj
