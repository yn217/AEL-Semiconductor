"""Compatibility module. Implementation lives in sael.ai.providers."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.ai.providers", run_name="__main__", alter_sys=True)
else:
    from sael.ai import providers as _implementation
    sys.modules[__name__] = _implementation
