"""Compatibility module. Implementation lives in sael.core.selection_sync."""
import sys
from sael.core import selection_sync as _implementation

sys.modules[__name__] = _implementation
