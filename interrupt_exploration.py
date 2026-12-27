"""Compatibility module. Implementation lives in sael.analysis.interrupt_exploration."""
import sys
from sael.analysis import interrupt_exploration as _implementation

sys.modules[__name__] = _implementation
