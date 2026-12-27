"""Compatibility module. Implementation lives in sael.core.gui_obligation_ledger."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.gui_obligation_ledger", run_name="__main__", alter_sys=True)
else:
    from sael.core import gui_obligation_ledger as _implementation
    sys.modules[__name__] = _implementation
