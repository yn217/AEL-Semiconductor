"""Compatibility module. Implementation lives in sael.combination.interaction_cases."""
import sys
from sael.combination import interaction_cases as _implementation

sys.modules[__name__] = _implementation
