"""Compatibility module. Implementation lives in sael.core.source_anchor_bridge."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.source_anchor_bridge", run_name="__main__", alter_sys=True)
else:
    from sael.core import source_anchor_bridge as _implementation
    sys.modules[__name__] = _implementation
