"""Compatibility module. Implementation lives in sael.analysis.analysis_budget. """
import sys
from sael.analysis import analysis_budget as _implementation

sys.modules[__name__] = _implementation
