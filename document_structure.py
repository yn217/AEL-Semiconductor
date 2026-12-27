"""Compatibility module. Implementation lives in sael.core.document_structure."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.document_structure", run_name="__main__", alter_sys=True)
else:
    from sael.core import document_structure as _implementation
    sys.modules[__name__] = _implementation
