"""Compatibility module. Implementation lives in sael.project.project_backup."""
import sys
from sael.project import project_backup as _implementation

sys.modules[__name__] = _implementation
