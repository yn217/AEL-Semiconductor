"""Compatibility module. Implementation lives in sael.analysis.acceptance_audit."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.analysis.acceptance_audit", run_name="__main__", alter_sys=True)
else:
    from sael.analysis import acceptance_audit as _implementation
    sys.modules[__name__] = _implementation
