"""Compatibility module. Implementation lives in sael.project.soc_fixture_inventory."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.project.soc_fixture_inventory", run_name="__main__", alter_sys=True)
else:
    from sael.project import soc_fixture_inventory as _implementation
    sys.modules[__name__] = _implementation
