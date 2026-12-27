"""Compatibility module. Implementation lives in sael.core.document_source."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.document_source", run_name="__main__", alter_sys=True)
else:
    from sael.core import document_source as _implementation
    sys.modules[__name__] = _implementation
