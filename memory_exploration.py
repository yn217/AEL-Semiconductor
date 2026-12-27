"""Compatibility module. Implementation lives in sael.analysis.memory_exploration."""
import sys
from sael.analysis import memory_exploration as _implementation

sys.modules[__name__] = _implementation
