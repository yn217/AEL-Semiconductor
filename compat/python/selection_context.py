"""Compatibility module. Implementation lives in sael.core.selection_context."""
import sys
from sael.core import selection_context as _implementation

sys.modules[__name__] = _implementation
