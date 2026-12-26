"""Compatibility module. Implementation lives in sael.analysis.performance_summary."""
import sys
from sael.analysis import performance_summary as _implementation

sys.modules[__name__] = _implementation
