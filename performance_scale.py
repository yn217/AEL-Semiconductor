"""Compatibility module. Implementation lives in sael.analysis.performance_scale."""
import sys
from sael.analysis import performance_scale as _implementation

sys.modules[__name__] = _implementation
