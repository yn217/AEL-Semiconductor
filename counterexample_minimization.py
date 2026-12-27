"""Compatibility module. Implementation lives in sael.analysis.counterexample_minimization."""
import sys
from sael.analysis import counterexample_minimization as _implementation

sys.modules[__name__] = _implementation
