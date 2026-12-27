"""Compatibility module. Implementation lives in sael.analysis.exploration_pruning."""
import sys
from sael.analysis import exploration_pruning as _implementation

sys.modules[__name__] = _implementation
