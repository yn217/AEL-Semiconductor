"""Compatibility module. Implementation lives in sael.core.clock_reset_domain."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.clock_reset_domain", run_name="__main__", alter_sys=True)
else:
    from sael.core import clock_reset_domain as _implementation
    sys.modules[__name__] = _implementation
