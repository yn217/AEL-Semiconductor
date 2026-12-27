"""Compatibility module. Implementation lives in sael.core.pass_workbench."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.pass_workbench", run_name="__main__", alter_sys=True)
else:
    from sael.core import pass_workbench as _implementation
    sys.modules[__name__] = _implementation
