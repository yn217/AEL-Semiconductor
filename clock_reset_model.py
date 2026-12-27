"""Compatibility module. Implementation lives in sael.core.clock_reset_model."""
import sys
from sael.core import clock_reset_model as _implementation

sys.modules[__name__] = _implementation
