"""Compatibility module. Implementation lives in sael.combination.gap_journal."""
import sys
from sael.combination import gap_journal as _implementation

sys.modules[__name__] = _implementation
