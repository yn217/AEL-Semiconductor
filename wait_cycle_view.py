"""Compatibility module. Implementation lives in sael.analysis.wait_cycle_view."""
import sys
from sael.analysis import wait_cycle_view as _implementation

sys.modules[__name__] = _implementation
