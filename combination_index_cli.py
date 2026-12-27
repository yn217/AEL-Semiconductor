"""Compatibility module. Implementation lives in sael.combination.combination_index_cli."""
import sys
from sael.combination import combination_index_cli as _implementation

sys.modules[__name__] = _implementation
