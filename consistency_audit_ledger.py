"""Compatibility module. Implementation lives in sael.analysis.consistency_audit_ledger."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.analysis.consistency_audit_ledger", run_name="__main__", alter_sys=True)
else:
    from sael.analysis import consistency_audit_ledger as _implementation
    sys.modules[__name__] = _implementation
