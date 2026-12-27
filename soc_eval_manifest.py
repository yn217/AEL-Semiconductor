"""Compatibility module. Implementation lives in sael.project.soc_eval_manifest."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.project.soc_eval_manifest", run_name="__main__", alter_sys=True)
else:
    from sael.project import soc_eval_manifest as _implementation
    sys.modules[__name__] = _implementation
