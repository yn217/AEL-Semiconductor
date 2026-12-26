"""Compatibility module. Implementation lives in sael.analysis.bounded_solver. """
import sys
from sael.analysis import bounded_solver as _implementation

sys.modules[__name__] = _implementation
