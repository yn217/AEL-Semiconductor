"""Compatibility module. Implementation lives in sael.combination.integer_partitions."""
import sys
from sael.combination import integer_partitions as _implementation

sys.modules[__name__] = _implementation
