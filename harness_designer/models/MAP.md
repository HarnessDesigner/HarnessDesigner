## FILES

#### deutsch terminal female solid.stl

Fallback 3D model for Deutsch-family female terminals. `objects/objects_3d/terminal.py`'s `Terminal`
hardcodes this file for a specific set of Deutsch part-number prefixes (e.g. `0462-004`, `0462-005`,
`0462-006`, `0462-201`, `0462-203`) when no vendor-supplied `model3d` exists for that part.

#### deutsch terminal male solid.stl

Same mechanism as the female file above, for male Deutsch part-number prefixes (e.g. `2362989-1`,
`5960-203-04141`, `0460-256`, `0460-002`, `0460-010`, `0460-202`, `0460-204`).

#### generic housing male DCS-2 2.8 12 way.stl

Hand built stand-in for Aptiv 35497011 (no model from the maker), sized to take the female 35497012: its shroud,
keyways and latch window come from the female's own model, with the same 4 x 3 cavity grid (5.0 x 5.5 mm) and the
recorded 27.5 x 32.0 x 35.5 mm. +Z is forward, +Y up. Cavities are 0.5 mm marks on the shroud floor and the back
face, as in the maker's model, not through holes. Nothing assigns it to the part automatically.

#### generic terminal female 1.2.stp

Generic fallback STEP model for a female terminal, blade size 1.2 mm. See "generic terminal male 1.2.stp"
below for the shared mechanism every `generic terminal <gender> <size>[ round].stp` file follows.

#### generic terminal female 1.5.stp

Generic fallback STEP model for a female terminal, blade size 1.5 mm. Same mechanism as the other
`generic terminal *` files — see "generic terminal male 1.2.stp" below.

#### generic terminal female 2.6 round.stp

Generic fallback STEP model for a female terminal, round pin size 2.6 mm. Same mechanism as the other
`generic terminal *` files — see "generic terminal male 1.2.stp" below.

#### generic terminal female 2.8.stp

Generic fallback STEP model for a female terminal, blade size 2.8 mm. Same mechanism as the other
`generic terminal *` files — see "generic terminal male 1.2.stp" below.

#### generic terminal female 4.8.stp

Generic fallback STEP model for a female terminal, blade size 4.8 mm. Same mechanism as the other
`generic terminal *` files — see "generic terminal male 1.2.stp" below.

#### generic terminal female 6.3.stp

Generic fallback STEP model for a female terminal, blade size 6.3 mm. Same mechanism as the other
`generic terminal *` files — see "generic terminal male 1.2.stp" below.

#### generic terminal male 1.2.stp

Generic fallback STEP model for a male terminal, blade size 1.2 mm. All `generic terminal <gender>
<size>[ round].stp` files (female and male, this one and the ones below/above) follow the same mechanism:
`Terminal.__init__` (`objects/objects_3d/terminal.py`) builds the filename as `f'generic terminal {gender}
{blade_size}[ round].stp'` from the part's own `gender`/`blade_size` fields (the `" round"` suffix is added
for round-pin sizes) and, if a file by that exact name exists in this directory, inserts it as the part's
`model3d` when the part itself has no specific vendor-supplied 3D model — i.e. this whole directory
(`_GENERIC_MODEL_PATH`, also referenced the same way from `handlers/terminal_handler.py`) is a last-resort,
size-matched placeholder shape library, not real manufacturer models. Not Python source; `.stp` is a STEP
3D geometry file read by the app's model-loading pipeline (`resource_downloader/collect.py`/`model_convert.py`), not by
anything in this directory itself.

**Size is rounded to one decimal (2026-11-19):** `terminal._generic_blade_size` rounds the part's `blade_size` (half up) before
the name is built (`2.79` -> `2.8`, `4.75` -> `4.8`, `0.64`/`0.635`/`0.63` -> `0.6`, `1.57` -> `1.6`, `6.35` -> `6.4`), so catalog sizes
that differ only in the second decimal share one file, and a size lands where it rounds (`6.3` and `6.35` are two files). A file
named with a second decimal (`generic terminal male 6.35.stp`) is never looked up: name it `6.4`. A terminal with no gender of its
own takes its housing's (`terminal._generic_gender`). The round flag (`round_terminal`, set for pin-diameter terminals) adds the
` round` suffix: a round 1.57 pin asks for `generic terminal <gender> 1.6 round.stp`.

#### generic terminal male 1.5.stp

Generic fallback STEP model for a male terminal, blade size 1.5 mm. Same mechanism as "generic terminal
male 1.2.stp" above.

#### generic terminal male 10.0.stp

Generic fallback STEP model for a male terminal, blade size 10.0 mm. Same mechanism as "generic terminal
male 1.2.stp" above.

#### generic terminal male 2.4 round.stp

Generic fallback STEP model for a male terminal, round pin size 2.4 mm. Same mechanism as "generic
terminal male 1.2.stp" above.

#### generic terminal male 2.6 round.stp

Generic fallback STEP model for a male terminal, round pin size 2.6 mm. Same mechanism as "generic
terminal male 1.2.stp" above.

#### generic terminal male 2.8.stp

Generic fallback STEP model for a male terminal, blade size 2.8 mm. Same mechanism as "generic terminal
male 1.2.stp" above.

#### generic terminal male 4.8.stp

Generic fallback STEP model for a male terminal, blade size 4.8 mm. Same mechanism as "generic terminal
male 1.2.stp" above.

#### generic terminal male 6.3.stp

Generic fallback STEP model for a male terminal, blade size 6.3 mm. Same mechanism as "generic terminal
male 1.2.stp" above.

#### generic terminal male 6.4.stp

Generic fallback STEP model for a male terminal, blade size 6.4 mm (renamed from `6.35` on 2026-11-19: a size is rounded to one decimal, so 6.35 looks for 6.4). Same mechanism as "generic terminal
male 1.2.stp" above.

#### generic terminal female 0.5.stp

Generic fallback STEP model for a female terminal, blade size 0.5 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1939992-2 (blade/pin 0.5 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 0.6.stp

Generic fallback STEP model for a female terminal, blade size 0.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 1-1411552-1 (blade/pin 0.63 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 0.8.stp

Generic fallback STEP model for a female terminal, blade size 0.8 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 1674335-4 (blade/pin 0.8 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 0.9.stp

Generic fallback STEP model for a female terminal, blade size 0.9 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 1-1318106-1 (blade/pin 0.9 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 1.0.stp

Generic fallback STEP model for a female terminal, blade size 1.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1939351-1 (blade/pin 1.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 1.3.stp

Generic fallback STEP model for a female terminal, blade size 1.3 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 62352-1 (blade/pin 1.27 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 1.6.stp

Generic fallback STEP model for a female terminal, blade size 1.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 1241380-1 (blade/pin 1.6 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 1.8.stp

Generic fallback STEP model for a female terminal, blade size 1.8 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 173631-2 (blade/pin 1.8 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 2.3.stp

Generic fallback STEP model for a female terminal, blade size 2.3 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 368287-1 (blade/pin 2.3 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 2.4.stp

Generic fallback STEP model for a female terminal, blade size 2.4 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 61813-1 (blade/pin 2.36 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 2.5.stp

Generic fallback STEP model for a female terminal, blade size 2.5 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1981379-1 (blade/pin 2.5 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 2.6.stp

Generic fallback STEP model for a female terminal, blade size 2.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 60252-1 (blade/pin 2.62 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 3.0.stp

Generic fallback STEP model for a female terminal, blade size 3.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 2058302-2 (blade/pin 3.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 3.2.stp

Generic fallback STEP model for a female terminal, blade size 3.2 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 2408840-4 (blade/pin 3.2 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 5.2.stp

Generic fallback STEP model for a female terminal, blade size 5.2 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 968073-3 (blade/pin 5.2 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 6.4.stp

Generic fallback STEP model for a female terminal, blade size 6.4 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 1318985-6 (blade/pin 6.4 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 7.9.stp

Generic fallback STEP model for a female terminal, blade size 7.9 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 160557-2 (blade/pin 7.92 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 8.0.stp

Generic fallback STEP model for a female terminal, blade size 8.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1-2208766-3 (blade/pin 8.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 9.5.stp

Generic fallback STEP model for a female terminal, blade size 9.5 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 2-1563842-1 (blade/pin 9.5 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 0.6 round.stp

Generic fallback STEP model for a female terminal, round pin size 0.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 60-0463-013-P00 (blade/pin 0.6 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 0.8 round.stp

Generic fallback STEP model for a female terminal, round pin size 0.8 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 205544-1 (blade/pin 0.76 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 1.0 round.stp

Generic fallback STEP model for a female terminal, round pin size 1.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 60-0159-011-P00 (blade/pin 1.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 1.1 round.stp

Generic fallback STEP model for a female terminal, round pin size 1.1 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 2327554-1 (blade/pin 1.1 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 1.6 round.stp

Generic fallback STEP model for a female terminal, round pin size 1.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 164155-6 (blade/pin 1.6 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal female 2.4 round.stp

Generic fallback STEP model for a female terminal, round pin size 2.4 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of Deutsch part 0462-203-12141 (blade/pin 2.4 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 0.5.stp

Generic fallback STEP model for a male terminal, blade size 0.5 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 172782-5 (blade/pin 0.5 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 0.6.stp

Generic fallback STEP model for a male terminal, blade size 0.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 170430-1 (blade/pin 0.64 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 0.7.stp

Generic fallback STEP model for a male terminal, blade size 0.7 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 1-338097-1 (blade/pin 0.7 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 0.8.stp

Generic fallback STEP model for a male terminal, blade size 0.8 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 917571-4 (blade/pin 0.8 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 1.0.stp

Generic fallback STEP model for a male terminal, blade size 1.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 3-1419158-1 (blade/pin 1.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 1.6.stp

Generic fallback STEP model for a male terminal, blade size 1.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1703278-2 (blade/pin 1.6 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 1.8.stp

Generic fallback STEP model for a male terminal, blade size 1.8 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1897641-1 (blade/pin 1.8 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 2.3.stp

Generic fallback STEP model for a male terminal, blade size 2.3 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 936260-1 (blade/pin 2.3 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 2.5.stp

Generic fallback STEP model for a male terminal, blade size 2.5 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1981377-2 (blade/pin 2.5 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 3.0.stp

Generic fallback STEP model for a male terminal, blade size 3.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 2058301-2 (blade/pin 3.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 3.2.stp

Generic fallback STEP model for a male terminal, blade size 3.2 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 2408841-4 (blade/pin 3.2 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 5.8.stp

Generic fallback STEP model for a male terminal, blade size 5.8 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 2-963735-1 (blade/pin 5.8 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 8.0.stp

Generic fallback STEP model for a male terminal, blade size 8.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1544967-1 (blade/pin 8.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 9.5.stp

Generic fallback STEP model for a male terminal, blade size 9.5 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1-2287018-3 (blade/pin 9.5 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 0.6 round.stp

Generic fallback STEP model for a male terminal, round pin size 0.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 61.178.11 (blade/pin 0.6 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 0.8 round.stp

Generic fallback STEP model for a male terminal, round pin size 0.8 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 211901-5 (blade/pin 0.76 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 1.0 round.stp

Generic fallback STEP model for a male terminal, round pin size 1.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 61-0020-011-P00 (blade/pin 1.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 1.1 round.stp

Generic fallback STEP model for a male terminal, round pin size 1.1 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 1934185-1 (blade/pin 1.14 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 1.6 round.stp

Generic fallback STEP model for a male terminal, round pin size 1.6 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of AMP part 1-66471-7 (blade/pin 1.6 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

#### generic terminal male 8.0 round.stp

Generic fallback STEP model for a male terminal, round pin size 8.0 mm. Same mechanism as "generic terminal male 1.2.stp" above. Downloaded 2026-11-19 from the model of TE Connectivity part 2390840-2 (blade/pin 8.0 mm), a real terminal that rounds to the same size; replace it with a cleaner model of this size at any time.

## FOLDERS

#### housing_pieces/

STL pieces a stand-in housing is stitched from by `shapes/generic_housing.py`. See `housing_pieces/MAP.md`.
