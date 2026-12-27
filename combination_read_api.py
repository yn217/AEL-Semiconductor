"""Compatibility module. Implementation lives in sael.combination.combination_read_api."""
import sys
from sael.combination import combination_read_api as _implementation

sys.modules[__name__] = _implementation
