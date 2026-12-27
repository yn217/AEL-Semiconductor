"""Compatibility module. Implementation lives in sael.core.release_bundle."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.release_bundle", run_name="__main__", alter_sys=True)
else:
    from sael.core import release_bundle as _implementation
    sys.modules[__name__] = _implementation
