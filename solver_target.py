"""Compatibility module. Implementation lives in sael.analysis.solver_target."""
import sys
from sael.analysis import solver_target as _implementation

sys.modules[__name__] = _implementation
