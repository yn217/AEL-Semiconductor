"""Compatibility module. Implementation lives in sael.verification.regression_management."""
import sys
from sael.verification import regression_management as _implementation

sys.modules[__name__] = _implementation
