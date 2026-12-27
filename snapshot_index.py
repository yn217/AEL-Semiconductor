"""Compatibility module. Implementation lives in sael.server.snapshot_index."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.server.snapshot_index", run_name="__main__", alter_sys=True)
else:
    from sael.server import snapshot_index as _implementation
    sys.modules[__name__] = _implementation
