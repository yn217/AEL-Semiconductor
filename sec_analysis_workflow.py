"""Compatibility module. Implementation lives in sael.core.sec_analysis_workflow."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.sec_analysis_workflow", run_name="__main__", alter_sys=True)
else:
    from sael.core import sec_analysis_workflow as _implementation
    sys.modules[__name__] = _implementation
