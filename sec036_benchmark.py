"""Compatibility module. Implementation lives in sael.core.sec036_benchmark."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.sec036_benchmark", run_name="__main__", alter_sys=True)
else:
    from sael.core import sec036_benchmark as _implementation
    sys.modules[__name__] = _implementation
