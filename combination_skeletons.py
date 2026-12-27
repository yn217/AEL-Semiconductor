"""Compatibility module. Implementation lives in sael.combination.combination_skeletons."""
import sys
from sael.combination import combination_skeletons as _implementation

sys.modules[__name__] = _implementation
