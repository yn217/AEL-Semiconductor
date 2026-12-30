"""Compatibility module. Implementation lives in sael.analysis.power_order."""
import sys
from sael.analysis import power_order as _implementation

sys.modules[__name__] = _implementation
