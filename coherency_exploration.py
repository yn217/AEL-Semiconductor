"""Compatibility module. Implementation lives in sael.analysis.coherency_exploration."""
import sys
from sael.analysis import coherency_exploration as _implementation

sys.modules[__name__] = _implementation
