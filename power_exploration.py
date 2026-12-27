"""Compatibility module. Implementation lives in sael.analysis.power_exploration."""
import sys
from sael.analysis import power_exploration as _implementation

sys.modules[__name__] = _implementation
