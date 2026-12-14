# © 2025-2026 Kevin G. Schlosser

"""
Bill of materials rows and the functions that build them from a project.

Pure data computation for the BOM Builder dialog: there are no Qt widgets
here, only the row dataclasses the dialog's view widgets render and the
functions that walk a
:class:`~harness_designer.objects.project.Project` to build them.
"""

from typing import TYPE_CHECKING

from dataclasses import dataclass, field

from .. import image as _image
from .. import check_types as _check_types


if TYPE_CHECKING:
    from . import project as _project
    from ..database.global_db import wire as _wire
    from ..database.project_db import pjt_cable as _pjt_cable
    from ..database.project_db import pjt_wire as _pjt_wire


@dataclass
class BomLineItem:
    """
    One row of the flat parts list view (view 1).

    Attributes:

    * manufacturer: Name of the part's manufacturer.
    * part_number: Catalog part number.
    * description: Catalog description of the part.
    * quantity: Instance count, or the total length in millimetres (excess
                included) when *is_length* is true.
    * is_length: Whether *quantity* is a length rather than a count.
    """

    manufacturer: str
    part_number: str
    description: str
    quantity: float
    is_length: bool


@dataclass
class HousingTreeNode:
    """
    One node of the housing tree view (view 2).

    Attributes:

    * kind: What the node is: ``'housing'``, ``'cpa_lock'``, ``'cover'``,
            ``'boot'``, ``'seal'``, ``'tpa_lock_1'``, ``'tpa_lock_2'`` or
            ``'terminal'``. The dialog maps these to display labels.
    * manufacturer: Name of the part's manufacturer.
    * part_number: Catalog part number.
    * description: Catalog description of the part.
    * awg_min: Smallest wire size the part lists. Only set for terminals.
    * awg_max: Largest wire size the part lists. Only set for terminals.
    * children: The nodes nested under this one.
    """

    kind: str
    manufacturer: str
    part_number: str
    description: str
    awg_min: int | None = None
    awg_max: int | None = None
    children: list["HousingTreeNode"] = field(default_factory=list)


@dataclass
class WireCutRow:
    """
    One row of the wire cut sheet view (view 3), one per wire instance.

    Attributes:

    * manufacturer: Name of the wire's manufacturer.
    * part_number: Catalog part number.
    * description: Catalog description of the wire.
    * awg: Wire size in AWG.
    * mm2: Wire size in square millimetres.
    * num_conductors: Number of conductors in the wire.
    * shielded: Whether the wire is shielded.
    * exact_length_mm: Length of the wire as placed, in millimetres.
    * length_with_excess_mm: *exact_length_mm* plus the fabrication excess.
    * icon: Picture of the catalog wire.
    """

    manufacturer: str
    part_number: str
    description: str
    awg: int
    mm2: float
    num_conductors: int
    shielded: bool
    exact_length_mm: float
    length_with_excess_mm: float
    icon: _image.Image


@dataclass
class CableCutRow:
    """
    One row of the cable cut sheet view (view 4), one per placed cable.

    A cable is bought and cut as one piece: its trunk, plus the stretch at
    each split end that the jacket is stripped off. The conductors of a split
    end continue as leads, so they are part of the same piece, not stock of
    their own.

    Attributes:

    * manufacturer: Name of the cable's manufacturer.
    * part_number: Catalog part number.
    * description: Catalog description of the cable.
    * awg: Conductor size in AWG.
    * mm2: Conductor size in square millimetres.
    * num_conductors: Number of conductors in the cable.
    * shielded: Whether the cable is shielded.
    * trunk_length_mm: Length of the trunk, in millimetres.
    * start_split_mm: Stripped stretch at the start end, in millimetres.
    * stop_split_mm: Stripped stretch at the stop end, in millimetres.
    * exact_length_mm: Trunk plus both split stretches, in millimetres.
    * length_with_excess_mm: *exact_length_mm* plus the fabrication excess.
    * icon: Picture of the catalog cable.
    """

    manufacturer: str
    part_number: str
    description: str
    awg: int
    mm2: float
    num_conductors: int
    shielded: bool
    trunk_length_mm: float
    start_split_mm: float
    stop_split_mm: float
    exact_length_mm: float
    length_with_excess_mm: float
    icon: _image.Image


@dataclass
class BundleCutRow:
    """
    One row of the bundle cut sheet view (view 4), one per bundle instance.

    Attributes:

    * manufacturer: Name of the covering's manufacturer.
    * part_number: Catalog part number.
    * description: Catalog description of the covering.
    * dia_min_mm: Smallest diameter the catalog part takes, in millimetres.
    * dia_max_mm: Largest diameter the catalog part takes, in millimetres.
    * exact_length_mm: Length of the bundle as placed, in millimetres.
    * length_with_excess_mm: *exact_length_mm* plus the fabrication excess.
    """

    manufacturer: str
    part_number: str
    description: str
    dia_min_mm: float
    dia_max_mm: float
    exact_length_mm: float
    length_with_excess_mm: float


_MM_PER_INCH = 25.4


@_check_types.do
def format_length(length_mm: float) -> str:
    """
    Format a length as inches, feet and inches, and millimetres.

    The result looks like ``70.0in (5'10")(1778mm)``. Cutable stock is bought
    by the foot, so the feet and inches part is rounded to the nearest whole
    inch.

    :param length_mm: The length in millimetres.
    :type length_mm: float

    :returns: The formatted length.
    :rtype: str
    """

    inches = length_mm / _MM_PER_INCH
    whole_inches = int(round(inches))
    feet, rem_inches = divmod(whole_inches, 12)

    return f'{inches:.1f}in ({feet}\'{rem_inches}")({length_mm:.0f}mm)'


@_check_types.do
def cable_cut_length_mm(db_cable: "_pjt_cable.PJTCable") -> float:
    """
    Work out the length of cable that has to be cut for a placed cable.

    That is its trunk (``length_mm``, which stops at the split plane of a
    split end) plus the distance each split end was moved in
    (``start_split_mm`` / ``stop_split_mm``, the stretch whose jacket is
    stripped so the conductors can lead off).

    :param db_cable: The placed cable.
    :type db_cable: :class:`~harness_designer.database.project_db.pjt_cable.PJTCable`

    :returns: The length in millimetres.
    :rtype: float
    """

    return db_cable.length_mm + db_cable.start_split_mm + db_cable.stop_split_mm


@_check_types.do
def resolve_wire_icon(pjt_wire: "_pjt_wire.PJTWire | _wire.Wire") -> _image.Image:
    """
    Get a 100x25 picture of a wire's catalog part.

    The picture is a single wire, a twisted pair or triple, a cable or coax,
    see ``images.build_wire``. ``images.no_image`` is used for a wire that
    cannot be drawn or when drawing it raises.

    :param pjt_wire: The wire instance to draw a swatch for, or a catalog
                     wire (a placed cable is drawn from its part).
    :type pjt_wire: :class:`~harness_designer.database.project_db.pjt_wire.PJTWire`
                    | :class:`~harness_designer.database.global_db.wire.Wire`

    :returns: The picture, resized to 100x25.
    :rtype: :class:`~harness_designer.image.Image`
    """

    try:
        img = _image.images.build_wire(pjt_wire)
    except Exception:
        img = None

    if img is None:
        img = _image.images.no_image

    return img.resize(100, 25)


@_check_types.do
def build_flat_list(
        project: "_project.Project",
        wire_excess_pct: float,
        bundle_excess_pct: float) -> list[BomLineItem]:
    """
    Total every catalog part used in a project, one row per part number.

    Wire, cable and bundle rows show a summed length in millimetres, with
    their excess percentage applied (a cable takes the wire percentage),
    instead of an instance count. Every other part type is a plain count. A
    lead of a split cable's conductor is not a wire to buy (it is the cable's
    own conductor, already in the cable's length), so it is left out.
    Instances with no catalog part are skipped.

    ``project.housings``, ``.terminals`` and so on are already flat lists of
    every instance (loaded straight from their project database table), so
    housing-seated and loose instances of the same part are both counted
    without any special casing.

    :param project: The project to aggregate.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire_excess_pct: Fabrication excess percentage applied to wire and
                            cable lengths.
    :type wire_excess_pct: float

    :param bundle_excess_pct: Fabrication excess percentage applied to bundle
                              lengths.
    :type bundle_excess_pct: float

    :returns: One :class:`BomLineItem` per distinct part number.
    :rtype: list[BomLineItem]
    """

    counts: dict[str, list] = {}  # part_number -> [manufacturer, description, count]
    lengths: dict[str, list] = {}  # part_number -> [manufacturer, description, total_mm]

    count_collections = (
        project.housings, project.terminals, project.seals, project.covers,
        project.boots, project.cpa_locks, project.tpa_locks, project.splices,
    )

    for collection in count_collections:
        for obj in collection:
            part = obj.db_obj.part
            if part is None:
                continue

            entry = counts.setdefault(
                part.part_number, [part.manufacturer.name, part.description, 0])
            entry[2] += 1

    for wire in project.wires:
        if wire.db_obj.is_cable_lead:
            continue

        part = wire.db_obj.part
        if part is None:
            continue

        entry = lengths.setdefault(
            part.part_number, [part.manufacturer.name, part.description, 0.0])
        entry[2] += wire.db_obj.length_mm

    for cable in project.cables:
        part = cable.db_obj.part
        if part is None:
            continue

        entry = lengths.setdefault(
            part.part_number, [part.manufacturer.name, part.description, 0.0])
        entry[2] += cable_cut_length_mm(cable.db_obj)

    wire_part_numbers = set(lengths.keys())

    for bundle in project.bundles:
        part = bundle.db_obj.part
        if part is None:
            continue

        entry = lengths.setdefault(
            part.part_number, [part.manufacturer.name, part.description, 0.0])
        entry[2] += bundle.db_obj.length_mm

    rows = [
        BomLineItem(mfg, part_number, desc, qty, is_length=False)
        for part_number, (mfg, desc, qty) in counts.items()
    ]

    for part_number, (mfg, desc, total_mm) in lengths.items():
        pct = wire_excess_pct if part_number in wire_part_numbers else bundle_excess_pct
        rows.append(BomLineItem(
            mfg, part_number, desc, total_mm * (1.0 + pct / 100.0), is_length=True))

    return rows


@_check_types.do
def build_housing_tree(project: "_project.Project") -> list[HousingTreeNode]:
    """
    Build one tree node per housing, with its parts nested underneath.

    The directly attached accessories and the seated terminals (each with its
    own seal) become children of the housing node. The order follows
    :meth:`~harness_designer.objects.housing.Housing.delete`: CPA lock, cover,
    boot, seal, TPA locks, then each cavity's terminal. Loose parts never
    appear here, only in :func:`build_flat_list`.

    :param project: The project to walk.
    :type project: :class:`~harness_designer.objects.project.Project`

    :returns: One :class:`HousingTreeNode` per housing that has a catalog
              part.
    :rtype: list[HousingTreeNode]
    """

    nodes = []

    for housing in project.housings:
        db_housing = housing.db_obj
        h_part = db_housing.part
        if h_part is None:
            continue

        root = HousingTreeNode(
            kind='housing', manufacturer=h_part.manufacturer.name,
            part_number=h_part.part_number, description=h_part.description)

        cpa_lock = db_housing.cpa_lock
        if cpa_lock is not None and cpa_lock.part is not None:
            part = cpa_lock.part
            root.children.append(HousingTreeNode(
                kind='cpa_lock', manufacturer=part.manufacturer.name,
                part_number=part.part_number, description=part.description))

        cover = db_housing.cover
        if cover is not None and cover.part is not None:
            part = cover.part
            root.children.append(HousingTreeNode(
                kind='cover', manufacturer=part.manufacturer.name,
                part_number=part.part_number, description=part.description))

        boot = db_housing.boot
        if boot is not None and boot.part is not None:
            part = boot.part
            root.children.append(HousingTreeNode(
                kind='boot', manufacturer=part.manufacturer.name,
                part_number=part.part_number, description=part.description))

        seal = db_housing.seal
        if seal is not None and seal.part is not None:
            part = seal.part
            root.children.append(HousingTreeNode(
                kind='seal', manufacturer=part.manufacturer.name,
                part_number=part.part_number, description=part.description))

        for kind, tpa_lock in (('tpa_lock_1', db_housing.tpa_lock1),
                               ('tpa_lock_2', db_housing.tpa_lock2)):
            if tpa_lock is None or tpa_lock.part is None:
                continue

            part = tpa_lock.part
            root.children.append(HousingTreeNode(
                kind=kind, manufacturer=part.manufacturer.name,
                part_number=part.part_number, description=part.description))

        for cavity in db_housing.cavities:
            if cavity is None:
                continue

            terminal = cavity.terminal
            if terminal is None or terminal.part is None:
                continue

            t_part = terminal.part
            terminal_node = HousingTreeNode(
                kind='terminal', manufacturer=t_part.manufacturer.name,
                part_number=t_part.part_number, description=t_part.description,
                awg_min=t_part.wire_size_awg_min, awg_max=t_part.wire_size_awg_max)

            # A terminal's own seal is linked via terminal_id (distinct
            # from the cavity-level seal, linked via cavity_id) -- see
            # PJTTerminal.seal / PJTCavity.seal.
            t_seal = terminal.seal
            if t_seal is not None and t_seal.part is not None:
                s_part = t_seal.part
                terminal_node.children.append(HousingTreeNode(
                    kind='seal', manufacturer=s_part.manufacturer.name,
                    part_number=s_part.part_number, description=s_part.description))

            root.children.append(terminal_node)

        nodes.append(root)

    return nodes


@_check_types.do
def build_wire_cut_sheet(
        project: "_project.Project", wire_excess_pct: float) -> list[WireCutRow]:
    """
    Build one row per physical wire in a project.

    This is a literal cut list, not a total by part number. Leads of a split
    cable's conductors and wires with no catalog part are left out.

    :param project: The project to walk.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire_excess_pct: Fabrication excess percentage applied to each
                            length.
    :type wire_excess_pct: float

    :returns: One :class:`WireCutRow` per wire instance.
    :rtype: list[WireCutRow]
    """

    rows = []

    for wire in project.wires:
        db_wire = wire.db_obj

        # a lead is the end of a cable's conductor: it is cut with the cable (see build_cable_cut_sheet)
        if db_wire.is_cable_lead:
            continue

        part = db_wire.part
        if part is None:
            continue

        exact = db_wire.length_mm
        rows.append(WireCutRow(
            manufacturer=part.manufacturer.name,
            part_number=part.part_number,
            description=part.description,
            awg=part.size_awg,
            mm2=part.size_mm2,
            num_conductors=part.num_conductors,
            shielded=part.shielded,
            exact_length_mm=exact,
            length_with_excess_mm=exact * (1.0 + wire_excess_pct / 100.0),
            icon=resolve_wire_icon(db_wire)))

    return rows


@_check_types.do
def build_cable_cut_sheet(
        project: "_project.Project", wire_excess_pct: float) -> list[CableCutRow]:
    """
    Build one row per placed cable in a project.

    Each row gives the length of cable to cut (:func:`cable_cut_length_mm`)
    with the fabrication excess applied, and how it divides into the trunk and
    the two split ends.

    :param project: The project to walk.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param wire_excess_pct: Fabrication excess percentage applied to each
                            length (a cable is wire stock).
    :type wire_excess_pct: float

    :returns: One :class:`CableCutRow` per cable that has a catalog part.
    :rtype: list[CableCutRow]
    """

    rows = []

    for cable in project.cables:
        db_cable = cable.db_obj
        part = db_cable.part
        if part is None:
            continue

        exact = cable_cut_length_mm(db_cable)
        rows.append(CableCutRow(
            manufacturer=part.manufacturer.name,
            part_number=part.part_number,
            description=part.description,
            awg=part.size_awg,
            mm2=part.size_mm2,
            num_conductors=part.num_conductors,
            shielded=part.shielded,
            trunk_length_mm=db_cable.length_mm,
            start_split_mm=db_cable.start_split_mm,
            stop_split_mm=db_cable.stop_split_mm,
            exact_length_mm=exact,
            length_with_excess_mm=exact * (1.0 + wire_excess_pct / 100.0),
            icon=resolve_wire_icon(part)))

    return rows


@_check_types.do
def build_bundle_cut_sheet(
        project: "_project.Project", bundle_excess_pct: float) -> list[BundleCutRow]:
    """
    Build one row per bundle covering in a project.

    The diameter columns show the catalog part's own ``min_dia`` / ``max_dia``
    range, which is a cut sheet's usual shape for a cover part. They are not
    ``PJTBundle.diameter``, which is this one bundle's effective diameter and
    the wrong shape for a spec range.

    :param project: The project to walk.
    :type project: :class:`~harness_designer.objects.project.Project`

    :param bundle_excess_pct: Fabrication excess percentage applied to each
                              length.
    :type bundle_excess_pct: float

    :returns: One :class:`BundleCutRow` per bundle that has a catalog part.
    :rtype: list[BundleCutRow]
    """

    rows = []

    for bundle in project.bundles:
        db_bundle = bundle.db_obj
        part = db_bundle.part
        if part is None:
            continue

        exact = db_bundle.length_mm
        rows.append(BundleCutRow(
            manufacturer=part.manufacturer.name,
            part_number=part.part_number,
            description=part.description,
            dia_min_mm=part.min_dia,
            dia_max_mm=part.max_dia,
            exact_length_mm=exact,
            length_with_excess_mm=exact * (1.0 + bundle_excess_pct / 100.0)))

    return rows
