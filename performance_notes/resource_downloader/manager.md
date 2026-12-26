# harness_designer/resource_downloader/manager.py

> Written when the downloads ran in child processes: line numbers and the `_process_worker` / `ProcessWorker` parts describe code that has since been replaced by pool threads. Moved to `resource_downloader/` on 2026-12-21 without re-measuring.

## Line 333-741 (`DownloadManager.__init__`, `start`, `run`) — the monitor loop
`run()` polls the image and model processes. Each pass calls `recv()` and `send()` on the image process, then `recv()` on each model process. If a pass produced no message, it waits up to 50 ms on `_wait_event` (lines 669-670). If a message was processed, the pass continues without waiting, so a busy stream of messages is handled as fast as it arrives. That is an acceptable polling design.

## Line 743-793 (`get_model`) — creates a new model process when none is free
Starts a new `ProcessWorker` (a whole Python process) when every existing model process is busy and the core count allows it. Process start-up is expensive (see `model_process.md`); the core-count cap keeps the number of processes bounded.

## Line 495-646 (nested `_do` closures) — one per message, passed to `CallAfter`
Each is cheap. They run on the UI thread.

## Line 388-482 (`get_image`, `get_datasheet`, `get_cad`) — forwarders
Each forwards to the image process's `add`. Cheap.
