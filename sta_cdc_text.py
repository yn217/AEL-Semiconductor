"""Compatibility module. Implementation lives in sael.core.sta_cdc_text."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.sta_cdc_text", run_name="__main__", alter_sys=True)
else:
    from sael.core import sta_cdc_text as _implementation
    sys.modules[__name__] = _implementation
