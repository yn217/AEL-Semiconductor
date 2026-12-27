"""Compatibility module. Implementation lives in sael.analysis.clock_reset_exploration."""
import sys
from sael.analysis import clock_reset_exploration as _implementation

sys.modules[__name__] = _implementation
