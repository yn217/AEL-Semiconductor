"""Compatibility module. Implementation lives in sael.analysis.failure_analysis_model."""
import sys
from sael.analysis import failure_analysis_model as _implementation

sys.modules[__name__] = _implementation
