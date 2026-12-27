"""Compatibility module. Implementation lives in sael.combination.partition_frontier."""
import sys
from sael.combination import partition_frontier as _implementation

sys.modules[__name__] = _implementation
