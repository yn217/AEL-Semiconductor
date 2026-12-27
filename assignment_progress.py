"""Compatibility module. Implementation lives in sael.ai.assignment_progress."""
import sys
from sael.ai import assignment_progress as _implementation

sys.modules[__name__] = _implementation
