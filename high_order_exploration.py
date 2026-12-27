"""Compatibility module. Implementation lives in sael.analysis.high_order_exploration."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.analysis.high_order_exploration", run_name="__main__", alter_sys=True)
else:
    from sael.analysis import high_order_exploration as _implementation
    sys.modules[__name__] = _implementation
