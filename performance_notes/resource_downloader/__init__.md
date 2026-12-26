# harness_designer/resource_downloader/__init__.py

## Whole file — imports only
Imports and `__all__`; nothing runs. It imports `manager`, which imports `pool` only (the handlers load when the manager starts). No runtime cost.
