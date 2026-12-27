"""Compatibility module. Implementation lives in sael.core.source_coverage_store."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.source_coverage_store", run_name="__main__", alter_sys=True)
else:
    from sael.core import source_coverage_store as _implementation
    sys.modules[__name__] = _implementation
