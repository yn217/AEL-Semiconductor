"""Compatibility module. Implementation lives in sael.project.project_write_lock."""
import sys
from sael.project import project_write_lock as _implementation

sys.modules[__name__] = _implementation
