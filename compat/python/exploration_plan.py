"""Compatibility module. Implementation lives in sael.analysis.exploration_plan."""
import sys
from sael.analysis import exploration_plan as _implementation

sys.modules[__name__] = _implementation
