"""Compatibility module. Implementation lives in sael.combination.sequence_workbench. """
import sys
from sael.combination import sequence_workbench as _implementation

sys.modules[__name__] = _implementation
