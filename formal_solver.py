"""Compatibility module. Implementation lives in sael.analysis.formal_solver. """
import sys
from sael.analysis import formal_solver as _implementation

sys.modules[__name__] = _implementation
