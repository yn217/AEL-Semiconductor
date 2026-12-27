"""Compatibility module. Implementation lives in sael.combination.matrix_index."""
import sys
from sael.combination import matrix_index as _implementation

sys.modules[__name__] = _implementation
