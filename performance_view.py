"""Compatibility module. Implementation lives in sael.analysis.performance_view."""
import sys
from sael.analysis import performance_view as _implementation

sys.modules[__name__] = _implementation
