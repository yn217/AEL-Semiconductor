"""Compatibility module. Implementation lives in sael.analysis.checker_assessment."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.analysis.checker_assessment", run_name="__main__", alter_sys=True)
else:
    from sael.analysis import checker_assessment as _implementation
    sys.modules[__name__] = _implementation
