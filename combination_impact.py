"""Compatibility module. Implementation lives in sael.analysis.combination_impact."""
import sys
from sael.analysis import combination_impact as _implementation

sys.modules[__name__] = _implementation
