"""Compatibility module. Implementation lives in sael.combination.condition_combination."""
import sys
from sael.combination import condition_combination as _implementation

sys.modules[__name__] = _implementation
