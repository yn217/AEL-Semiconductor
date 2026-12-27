"""Compatibility module. Implementation lives in sael.analysis.failure_analysis."""
import sys
from sael.analysis import failure_analysis as _implementation

sys.modules[__name__] = _implementation
