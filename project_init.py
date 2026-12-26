"""Compatibility module. Implementation lives in sael.project.project_init."""
import sys
from sael.project import project_init as _implementation

sys.modules[__name__] = _implementation
