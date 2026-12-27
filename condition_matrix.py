"""Compatibility module. Implementation lives in sael.combination.condition_matrix."""
import sys
from sael.combination import condition_matrix as _implementation

sys.modules[__name__] = _implementation
