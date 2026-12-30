"""Compatibility module. Implementation lives in sael.project.backup_restore."""
import sys

if __name__ == "__main__":
    import runpy
    runpy.run_module("sael.project.backup_restore", run_name="__main__", alter_sys=True)
else:
    from sael.project import backup_restore as _implementation
    sys.modules[__name__] = _implementation
