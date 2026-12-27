"""Compatibility module. Implementation lives in sael.core.uvm_adapter."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.uvm_adapter", run_name="__main__", alter_sys=True)
else:
    from sael.core import uvm_adapter as _implementation
    sys.modules[__name__] = _implementation
