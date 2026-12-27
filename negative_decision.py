"""Compatibility module. Implementation lives in sael.analysis.negative_decision."""
import sys
from sael.analysis import negative_decision as _implementation

sys.modules[__name__] = _implementation
