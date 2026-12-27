"""Compatibility module. Implementation lives in sael.verification.verify_workbench_evidence."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.verification.verify_workbench_evidence", run_name="__main__", alter_sys=True)
else:
    from sael.verification import verify_workbench_evidence as _implementation
    sys.modules[__name__] = _implementation
