"""Compatibility module. Implementation lives in sael.analysis.chiplet_exploration."""
import sys
from sael.analysis import chiplet_exploration as _implementation

sys.modules[__name__] = _implementation
