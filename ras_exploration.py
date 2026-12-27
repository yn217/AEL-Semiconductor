"""Compatibility module. Implementation lives in sael.analysis.ras_exploration."""
import sys
from sael.analysis import ras_exploration as _implementation

sys.modules[__name__] = _implementation
