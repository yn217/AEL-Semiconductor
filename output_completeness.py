"""Compatibility module. Implementation lives in sael.ai.output_completeness."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.ai.output_completeness", run_name="__main__", alter_sys=True)
else:
    from sael.ai import output_completeness as _implementation
    sys.modules[__name__] = _implementation
