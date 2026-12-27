"""Compatibility module. Implementation lives in sael.ai.ai_structured_output."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.ai.ai_structured_output", run_name="__main__", alter_sys=True)
else:
    from sael.ai import ai_structured_output as _implementation
    sys.modules[__name__] = _implementation
