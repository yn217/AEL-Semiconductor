"""Compatibility module. Implementation lives in sael.core.eda_report."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.eda_report", run_name="__main__", alter_sys=True)
else:
    from sael.core import eda_report as _implementation
    sys.modules[__name__] = _implementation
