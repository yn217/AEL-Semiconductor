"""Compatibility module. Implementation lives in sael.core.sdc_inspect."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.sdc_inspect", run_name="__main__", alter_sys=True)
else:
    from sael.core import sdc_inspect as _implementation
    sys.modules[__name__] = _implementation
