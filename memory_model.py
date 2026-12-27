"""Compatibility module. Implementation lives in sael.analysis.memory_model."""
import sys
from sael.analysis import memory_model as _implementation

sys.modules[__name__] = _implementation
