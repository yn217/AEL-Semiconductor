"""Compatibility module. Implementation lives in sael.combination.gap_record."""
import sys
from sael.combination import gap_record as _implementation

sys.modules[__name__] = _implementation
