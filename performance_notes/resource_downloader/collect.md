# harness_designer/resource_downloader/collect.py

File I/O. None of this is on a per-frame path; the concern is blocking the calling thread.

## Line 395-500 (`collect_resource`) — SQL round trips before any work
It issues a `SELECT value FROM settings` per call and another `SELECT extension FROM file_types` per local file. Over MySQL each is a network round trip. Both tables are tiny and almost never change, so a small module-level cache (filled on first use) would remove them; the memory cost is a few rows.

## Line 206-275 (`_download_model`), 317-385 (`_download_image`) — extension lookup per download
Each runs its own `file_types` SELECT (flagged as inside a loop). The same cache applies.

## Image reformat with Pillow
A downloaded image is opened, re-formatted into a 256 x 256 PNG and re-saved, then the original is removed. That is a full decode, resize and encode per image; acceptable for a one-off download. The working copy is released when `img` goes out of scope.
