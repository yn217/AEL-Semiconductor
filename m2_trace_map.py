"""Compatibility module. Implementation lives in sael.analysis.m2_trace_map."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.analysis.m2_trace_map", run_name="__main__", alter_sys=True)
else:
    from sael.analysis import m2_trace_map as _implementation
    sys.modules[__name__] = _implementation
