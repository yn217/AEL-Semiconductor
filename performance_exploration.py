"""Compatibility module. Implementation lives in sael.analysis.performance_exploration."""
import sys
from sael.analysis import performance_exploration as _implementation

sys.modules[__name__] = _implementation
