"""Compatibility module. Implementation lives in sael.combination.decision_diff."""
import sys
from sael.combination import decision_diff as _implementation

sys.modules[__name__] = _implementation
