"""Compatibility module. Implementation lives in sael.analysis.signal_validity."""
import sys
from sael.analysis import signal_validity as _implementation

sys.modules[__name__] = _implementation
