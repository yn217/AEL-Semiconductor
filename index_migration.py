"""Compatibility module. Implementation lives in sael.project.index_migration."""
import sys
from sael.project import index_migration as _implementation

sys.modules[__name__] = _implementation
