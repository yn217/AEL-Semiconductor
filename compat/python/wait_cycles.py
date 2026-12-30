"""Compatibility module. Implementation lives in sael.analysis.wait_cycles."""
import sys
from sael.analysis import wait_cycles as _implementation

sys.modules[__name__] = _implementation
