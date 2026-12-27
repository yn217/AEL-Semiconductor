"""Compatibility module. Implementation lives in sael.combination.interaction_record."""
import sys
from sael.combination import interaction_record as _implementation

sys.modules[__name__] = _implementation
