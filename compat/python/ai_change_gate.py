"""Compatibility module. Implementation lives in sael.core.ai_change_gate."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.ai_change_gate", run_name="__main__", alter_sys=True)
else:
    from sael.core import ai_change_gate as _implementation
    sys.modules[__name__] = _implementation
