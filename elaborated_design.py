"""Compatibility module. Implementation lives in sael.core.elaborated_design."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.elaborated_design", run_name="__main__", alter_sys=True)
else:
    from sael.core import elaborated_design as _implementation
    sys.modules[__name__] = _implementation
