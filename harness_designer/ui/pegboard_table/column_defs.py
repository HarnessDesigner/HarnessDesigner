# © 2025-2026 Kevin G. Schlosser

"""
The full catalog of optional columns for the peg-board wire table.

``COLUMN_DEFS`` is a FIXED, STABLE, index-addressed list. Its order must
never change (only append to the end) once shipped, since
``PJTPegboardTable.visible_columns`` stores a project's chosen columns as a
list of ints indexing into this exact list. Reordering or removing an entry
would silently repoint every saved project's column choices at the wrong
column.

Each entry is ``(label, info)`` where ``info`` is either:

* ``{'alias': ..., 'sql': ...}``: A real column, directly selectable in SQL.
                                  ``sql`` is the fully qualified expression
                                  (table alias + column) as used in the JOINs
                                  of :meth:`~harness_designer.ui.pegboard_table.wire_table.WireTable._build_query`.
                                  Cable and conductor rows may replace it
                                  with an expression of their own.
* ``{'alias': ..., 'computed': True}``: A column no single JOINed SELECT can
                                        express: the circuit aggregates
                                        (resistance, volts, load, voltage
                                        drop, weight, length) that
                                        ``PJTCircuit`` computes by walking
                                        terminals, splices and wire service
                                        loops in Python, the cavity name (a
                                        wire has an end at each of two
                                        terminals, so a JOIN would duplicate
                                        the row) and the branch.
                                        ``_build_query`` selects ``NULL`` at
                                        the column's position so row indexing
                                        stays aligned with every other column,
                                        and ``WireTable._cell_text`` works out
                                        the displayed text itself.

An entry may also carry ``'transition_only': True``: the column only exists
for a transition's table (the column checklist does not offer it for any
other anchor type). Today that is the branch column, which lists the
``branch_id`` of each of the transition's branches a wire passes through
(read from ``pjt_wire_paths``, the same source
``PJTTransitionBranch.wires`` uses).
"""

# Indices into this list are what PJTPegboardTable.visible_columns stores --
# APPEND ONLY, never reorder or remove an existing entry.
COLUMN_DEFS: list[tuple[str, dict]] = [
    ('Part Number', {'alias': 'part_number', 'sql': 'part.part_number'}),  # 0
    ('Description', {'alias': 'description', 'sql': 'part.description'}),  # 1
    ('Mfg', {'alias': 'manufacturer', 'sql': 'mfg.name'}),  # 2
    ('Family', {'alias': 'family', 'sql': 'family.name'}),  # 3
    ('Series', {'alias': 'series', 'sql': 'series.name'}),  # 4
    ('Color', {'alias': 'color', 'sql': 'color.name'}),  # 5
    ('Stripe Color', {'alias': 'stripe_color', 'sql': 'stripe_color.name'}),  # 6
    ('Min Temp (°F)', {'alias': 'min_temp', 'sql': 'min_temp.name'}),  # 7
    ('Max Temp (°F)', {'alias': 'max_temp', 'sql': 'max_temp.name'}),  # 8
    ('Jacket Material', {'alias': 'material', 'sql': 'material.name'}),  # 9
    ('Core Material', {'alias': 'core_material', 'sql': 'core_material.description'}),  # 10
    ('Conductor Count', {'alias': 'num_conductors', 'sql': 'part.num_conductors'}),  # 11
    ('Shielded', {'alias': 'shielded', 'sql': 'part.shielded'}),  # 12
    ('TPI', {'alias': 'tpi', 'sql': 'part.tpi'}),  # 13
    ('Size (dia mm)', {'alias': 'wire_size_dia', 'sql': 'part.wire_size_dia'}),  # 14
    ('Size (mm²)', {'alias': 'wire_size_cross', 'sql': 'part.wire_size_cross'}),  # 15
    ('Size (AWG)', {'alias': 'wire_size_awg', 'sql': 'part.wire_size_awg'}),  # 16
    ('OD (mm)', {'alias': 'od_mm', 'sql': 'part.od_mm'}),  # 17
    ('Strand Count', {'alias': 'strands', 'sql': 'part.strands'}),  # 18
    ('Filler Wire', {'alias': 'is_filler_wire', 'sql': 't.is_filler_wire'}),  # 19
    ('Notes', {'alias': 'wire_notes', 'sql': 't.notes'}),  # 20
    ('Circuit Number', {'alias': 'circuit_num', 'sql': 'circuit.circuit_num'}),  # 21
    ('Circuit Name', {'alias': 'circuit_name', 'sql': 'circuit.name'}),  # 22
    ('Circuit Notes', {'alias': 'circuit_notes', 'sql': 'circuit.notes'}),  # 23
    ('Circuit Description', {'alias': 'circuit_description', 'sql': 'circuit.description'}),  # 24
    ('Circuit Resistance', {'alias': 'circuit_resistance', 'computed': True}),  # 25
    ('Circuit Volts (V)', {'alias': 'circuit_volts', 'computed': True}),  # 26
    ('Circuit Load (ma)', {'alias': 'circuit_load', 'computed': True}),  # 27
    ('Circuit Voltage Drop (V)', {'alias': 'circuit_voltage_drop', 'computed': True}),  # 28
    ('Circuit Voltage Drop (%)', {'alias': 'circuit_voltage_drop_pct', 'computed': True}),  # 29
    ('Circuit Weight', {'alias': 'circuit_weight', 'computed': True}),  # 30
    ('Circuit Length', {'alias': 'circuit_length', 'computed': True}),  # 31
    ('Cavity Name', {'alias': 'cavity_name', 'computed': True}),  # 32
    ('Branch', {'alias': 'branch_index', 'computed': True, 'transition_only': True}),  # 33
]

# Shown when a peg-board table has never had its column selection saved
# (PJTPegboardTable.visible_columns == []) -- matches the columns asked for
# when this table was first proposed: circuit number, circuit name,
# manufacturer, part number ("wire model number"), AWG, mm² -- with the
# cavity name (32) leading, so it's the first data column.
DEFAULT_VISIBLE_COLUMNS: list[int] = [32, 21, 22, 2, 0, 16, 15]

# The same default for a transition's table, with the branch column (33)
# leading -- a transition's one table lists every branch's wires, so which
# branch each wire passes through is the first thing it needs to show.
DEFAULT_VISIBLE_COLUMNS_TRANSITION: list[int] = [33, 32, 21, 22, 2, 0, 16, 15]

# Reverse lookup (SQL alias -> COLUMN_DEFS index), used to translate a
# dragged header's new logical-column order back into COLUMN_DEFS indices
# for PJTPegboardTable.visible_columns.
ALIAS_TO_DEF_INDEX: dict[str, int] = {
    info['alias']: i for i, (_label, info) in enumerate(COLUMN_DEFS)
}
