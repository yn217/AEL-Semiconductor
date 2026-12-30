"""Compatibility module. Implementation lives in sael.verification.unittest_evidence."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.verification.unittest_evidence", run_name="__main__", alter_sys=True)
else:
    from sael.verification import unittest_evidence as _implementation
    sys.modules[__name__] = _implementation
