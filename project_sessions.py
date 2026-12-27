"""Compatibility module. Implementation lives in sael.project.project_sessions."""
import sys
from sael.project import project_sessions as _implementation

sys.modules[__name__] = _implementation
