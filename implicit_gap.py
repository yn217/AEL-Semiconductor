"""Compatibility module. Implementation lives in sael.analysis.implicit_gap."""
import sys
from sael.analysis import implicit_gap as _implementation

sys.modules[__name__] = _implementation
