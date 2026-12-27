"""Compatibility module. Implementation lives in sael.core.completion_workbench."""
import sys
from sael.core import completion_workbench as _implementation

sys.modules[__name__] = _implementation
