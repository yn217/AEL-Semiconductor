"""Compatibility module. Implementation lives in sael.core.clock_reset_view."""
import sys
from sael.core import clock_reset_view as _implementation

sys.modules[__name__] = _implementation
