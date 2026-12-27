"""Compatibility module. Implementation lives in sael.verification.regression_model."""
import sys
from sael.verification import regression_model as _implementation

sys.modules[__name__] = _implementation
