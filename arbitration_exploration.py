"""Compatibility module. Implementation lives in sael.analysis.arbitration_exploration."""
import sys
from sael.analysis import arbitration_exploration as _implementation

sys.modules[__name__] = _implementation
