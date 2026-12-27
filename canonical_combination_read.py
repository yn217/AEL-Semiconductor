"""Compatibility module. Implementation lives in sael.combination.canonical_combination_read."""
import sys
from sael.combination import canonical_combination_read as _implementation

sys.modules[__name__] = _implementation
