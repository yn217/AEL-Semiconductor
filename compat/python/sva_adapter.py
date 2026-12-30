"""Compatibility module. Implementation lives in sael.verification.sva_adapter."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.verification.sva_adapter", run_name="__main__", alter_sys=True)
else:
    from sael.verification import sva_adapter as _implementation
    sys.modules[__name__] = _implementation
