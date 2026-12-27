"""Compatibility module. Implementation lives in sael.verification.soc_evaluation_fixture."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.verification.soc_evaluation_fixture", run_name="__main__", alter_sys=True)
else:
    from sael.verification import soc_evaluation_fixture as _implementation
    sys.modules[__name__] = _implementation
