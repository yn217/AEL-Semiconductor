"""Compatibility module. Implementation lives in sael.combination.decision_table. """
import sys
from sael.combination import decision_table as _implementation

sys.modules[__name__] = _implementation
