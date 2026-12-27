"""Compatibility module. Implementation lives in sael.core.sarif_adapter."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.sarif_adapter", run_name="__main__", alter_sys=True)
else:
    from sael.core import sarif_adapter as _implementation
    sys.modules[__name__] = _implementation
