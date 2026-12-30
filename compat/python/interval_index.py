"""Compatibility module. Implementation lives in sael.core.interval_index."""
import sys
from sael.core import interval_index as _implementation

sys.modules[__name__] = _implementation
