"""Compatibility module. Implementation lives in sael.analysis.solver_reachability."""
import sys
from sael.analysis import solver_reachability as _implementation

sys.modules[__name__] = _implementation
