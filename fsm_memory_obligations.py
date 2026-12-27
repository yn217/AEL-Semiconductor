"""Compatibility module. Implementation lives in sael.core.fsm_memory_obligations."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.fsm_memory_obligations", run_name="__main__", alter_sys=True)
else:
    from sael.core import fsm_memory_obligations as _implementation
    sys.modules[__name__] = _implementation
