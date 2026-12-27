"""Compatibility module. Implementation lives in sael.core.schema_migration."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.core.schema_migration", run_name="__main__", alter_sys=True)
else:
    from sael.core import schema_migration as _implementation
    sys.modules[__name__] = _implementation
