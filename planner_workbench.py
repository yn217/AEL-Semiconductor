"""Compatibility module. Implementation lives in sael.core.planner_workbench."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.planner_workbench", run_name="__main__", alter_sys=True)
else:
    from sael.core import planner_workbench as _implementation
    sys.modules[__name__] = _implementation
