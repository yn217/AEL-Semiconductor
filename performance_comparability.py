"""Compatibility module. Implementation lives in sael.analysis.performance_comparability."""
import sys
from sael.analysis import performance_comparability as _implementation

sys.modules[__name__] = _implementation
