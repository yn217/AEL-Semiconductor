"""Compatibility module. Implementation lives in sael.combination.partition_space."""
import sys
from sael.combination import partition_space as _implementation

sys.modules[__name__] = _implementation
