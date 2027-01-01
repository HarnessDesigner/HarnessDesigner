# Database corrections

Parts in the database that are wrong or incomplete. Checked against the installed database on 2026-12-31.

- **Where to fix:** the data repo (`harness_designer_database`) and the installed database
  (`%APPDATA%\HarnessDesigner\harness_designer.db`). The app only downloads the database when the file is missing, so a fix
  in the repo does not reach an existing install.
- **Small sets** list each part. **Large sets** give the problem and a query that finds the parts.
- **Remove an entry** once it is fixed in both places.
- **Sizes:** a part with a 3D model gets its length, width and height from the model when the model loads.
- **Parts that are missing altogether** are not listed here: see [bosch_parts_to_add.json](bosch_parts_to_add.json) and
  [bosch_new_parts/](bosch_new_parts/).

## Parts to fix one by one

### Terminal dimensions to check

| Manufacturer | Part number | Length | Width | Height | Question |
|---|---|---|---|---|---|
| Yazaki | 7185-0905-02 | 6.56 | 26.80 | 15.00 | the length is the shortest side: in the wrong column? (no 3D model) |

### Seals that terminals list, with values missing

| Manufacturer | Part number | Missing |
|---|---|---|
| Molex | 2018612101 | outside and inside diameter |
| Molex | 2018612102 | outside and inside diameter |
| Molex | 349670002 (cavity plug) | outside and inside diameter |
| Molex | 643251332 | outside, inside and wire diameter |
| Molex | 643251345 | outside, inside and wire diameter |
| Molex | 643251358 | outside, inside and wire diameter |
| Molex | 643251366 | outside, inside and wire diameter |
| Yazaki | 7157-3582-90 | wire diameter (drawing gives none) |
| Yazaki | 7157-3593-80 | outside diameter (multi-hole mat seal, has no single one) |
| Yazaki | 7157-3596-30 | outside diameter (multi-hole mat seal, has no single one) |
| Yazaki | 7158-3084-40 | inside and wire diameter (its drawing file shows a blind plug) |
| Yazaki | 7158-3181-40 | inside and wire diameter (none found for AVX 10 mm²) |

### Yazaki seals: no conductor size, or a value to confirm

| Part number | Problem |
|---|---|
| 7158-3082-90 | no conductor size (mm², AWG) |
| 7158-3083 | no conductor size |
| 7158-3266-50 | no conductor size |
| 7158-3267 | no conductor size |
| 7158-3268-70 | no conductor size |
| 7158-3168-80 | wire diameter 1.8–1.9 is an estimate |
| 7157-3565-50 | inside diameter 1.50 taken from its silicone twin 7157-3560 (its own drawing shows a 2.20 counterbore) |
| 7158-3005-80 | 2 mm² from the newer drawing; the catalogue says 1.25 mm² |

### Compatible seals that do not fit the terminal (AMP and Bosch)

The seal is in the terminal's `compat_seals` but their conductor ranges do not overlap. Either the list entry or the seal's
stored size is wrong. (Yazaki has the same symptom in bulk, see the large sets.)

| Seal | Seal mm² | Listed on terminals (mm²) |
|---|---|---|
| AMP 828905 and 828905-1 | 1.5–2.5 | 1-929940-1, 2-929940-1, 929939-5, 929940-3 (0.5–1.0) |
| AMP 963293-1 | 1.5 | 17 terminals of 0.5–1.0, among them 1-929930-1, 1-964285-1, 927770-6 |
| AMP 963664-1 | 0.5–0.75 | 962885-1 (0.2–0.35) |
| Bosch 1 928 300 599 | 1.13–3.46 | 1 928 498 060 and 062 (0.5–1.0), 1 928 499 395, 396 and 397 (0.35) |
| Bosch 1 928 300 600 | 3.80–7.07 | 1 928 498 061 and 063 (1.5–2.5) |

### Bosch entries that need your decision

Evidence for each is in [bosch_database_corrections.json](bosch_database_corrections.json) (`"confidence": "check"`).

| Part number | Table | Question |
|---|---|---|
| 1 928 404 780 | housings | lists seals 1 928 300 599 and 600, which its drawing does not name |
| 1 928 406 068 | housings | mating list holds 406 066 and 067, which are inner contact housings of this assembly |
| 1 928 499 632 | terminals | maximum current 100 mA is implausible for a 4.8 mm blade |
| 1 928 405 783 | cpa_locks | described as a cover with CPA: move to covers? |
| 1 928 402 908 | housings | the drawing marks this number invalid: keep or remove? |
| 1 284 485 114 | housings | length 43.0 matches neither 46.5 (body) nor 53 (spring released) on the drawing |
| 1 220 703 004 | boots | height 20.5, drawing reads 15.5 |
| 1 280 703 026 | boots | width 22.5 and height 22.5, drawing reads 20.5 and 15.5 |
| 1 928 403 428 | tpa_locks | height 9.2 matches no dimension on 1 928 300 527.pdf |
| 1 928 403 429 | tpa_locks | height 14.2, same |
| 1 928 403 430 | tpa_locks | height 19.2, same |

### Bosch values still blank

No source gave them.

- **Housings, length / width / height:** 1 928 401 920, 1 928 404 195, 404 199, 404 200, 404 201, 404 202, 404 648, 404 706,
  404 707, 405 327, 405 642, 405 643, 405 772
- **Housings, minimum and maximum temperature:** 1 254 487 003, 1 928 403 095, 404 025, 404 275, 404 276
- **Terminals, maximum current:** 1 928 498 056, 498 057, 498 059, 499 420, 499 421, 499 629
- **Boots, length / width / height:** 1 280 703 031, 1 928 300 520, 300 527, 300 528, 300 529, 300 530, 300 531

### TE parts whose mm² and AWG ranges contradict each other

The stored size is TE's first mm² figure only. TE's two figures for each part are in
[te_wire_size_conflicts.json](te_wire_size_conflicts.json). Decide per part.

- **Terminals (13):** 1-331421-0, 1-794217-0, 32543, 34384, 485003-1, 6-66505-9, 61372-1, 626317-1, 63399-1, 63506-1,
  770835-3, D-141-0113, D-141-0228
- **Splices (10):** 1601953-1, 160631-3, 2825180-2, 321519, 34308, 5-1377173-8, 53915-2, 967398-000, B-008-13, D-436-37-COLD

## Large sets

### 268 wire seals with no wire diameter range

The app cannot match them to a wire. Aptiv 185, TE Connectivity 58,
AMP 12, Molex 7, Yazaki 5, KET 1. For 34 of the TE/AMP seals TE only publishes the bare conductor's size, not the
insulation diameter, so those need another source. **Fix:** `wire_size_dia_min` / `wire_size_dia_max` are the insulation
diameter the seal grips, from the maker's drawing.

```sql
SELECT m.name, s.part_number, s.description
FROM seals s
JOIN seal_types t ON t.id = s.type_id
JOIN manufacturers m ON m.id = s.mfg_id
WHERE t.name IN ('Single Wire Seal', 'Wire Seal', 'Cable Seal', 'Gang Wire Seal')
  AND (COALESCE(s.wire_size_dia_min, 0) = 0 OR COALESCE(s.wire_size_dia_max, 0) = 0)
ORDER BY m.name, s.part_number;
```

### 302 wire seals with no outside or inside diameter

Aptiv 187, TE Connectivity 74, AMP 22, Molex 9, Yazaki 6, Deutsch 3, KET 1. **Fix:** for a seal a terminal lists, the inside
diameter follows from the thinnest wire it takes and the outside diameter from the cavity size on the housing drawing.

```sql
SELECT m.name, s.part_number, t.name, s.o_dia, s.i_dia
FROM seals s
JOIN seal_types t ON t.id = s.type_id
JOIN manufacturers m ON m.id = s.mfg_id
WHERE t.name IN ('Single Wire Seal', 'Wire Seal', 'Cable Seal')
  AND (COALESCE(s.o_dia, 0) = 0 OR COALESCE(s.i_dia, 0) = 0)
ORDER BY m.name, s.part_number;
```

### 112 terminal and seal pairs whose conductor sizes do not overlap

35 seals on 73 terminals. 79 of the pairs are Yazaki, which lists seals by connector family rather than per terminal: with a
wire attached the app's size filter hides the wrong ones, without one it offers them all. The other 33 (AMP, Bosch) are
listed above.

```sql
SELECT t.part_number AS terminal, t.wire_size_cross_min, t.wire_size_cross_max,
       s.part_number AS seal, s.wire_size_cross_min, s.wire_size_cross_max
FROM terminals t
JOIN seals s ON instr(', ' || t.compat_seals || ',', ', ' || s.part_number || ',') > 0
WHERE t.compat_seals <> ''
  AND t.wire_size_cross_min > 0 AND t.wire_size_cross_max > 0
  AND s.wire_size_cross_min > 0 AND s.wire_size_cross_max > 0
  AND (t.wire_size_cross_max < s.wire_size_cross_min - 0.01
       OR t.wire_size_cross_min > s.wire_size_cross_max + 0.01)
ORDER BY s.part_number, t.part_number;
```

### 41 KET terminals whose length is not the longest side

Many hold what looks like the sheet or tab thickness (0.25 – 1.8 mm) as the length or the height, with the real length in
the width. A flat ring terminal can legitimately be wider than long. **Fix:** check each against its KET drawing.

```sql
SELECT t.part_number, t.length, t.width, t.height, t.blade_size, t.description
FROM terminals t
JOIN manufacturers m ON m.id = t.mfg_id
WHERE m.name = 'KET' AND t.length > 0
  AND (t.width > t.length * 1.5 OR t.height > t.length * 1.5)
ORDER BY t.part_number;
```

## Build bookkeeping

`builder/row_ids.txt` records about 1.06 million of the roughly 1.84 million row ids a database build assigns. Changing the
data can renumber the unrecorded rows on a rebuild.
