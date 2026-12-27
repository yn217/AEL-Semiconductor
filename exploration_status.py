"""Compatibility module. Implementation lives in sael.analysis.exploration_status."""
import sys
from sael.analysis import exploration_status as _implementation

sys.modules[__name__] = _implementation
