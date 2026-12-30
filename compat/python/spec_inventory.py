"""Compatibility module. Implementation lives in sael.core.spec_inventory."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.spec_inventory", run_name="__main__", alter_sys=True)
else:
    from sael.core import spec_inventory as _implementation
    sys.modules[__name__] = _implementation
