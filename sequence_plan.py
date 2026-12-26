"""Compatibility module. Implementation lives in sael.combination.sequence_plan. """
import sys
from sael.combination import sequence_plan as _implementation

sys.modules[__name__] = _implementation
