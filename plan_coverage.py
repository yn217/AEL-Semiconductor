"""Compatibility module. Implementation lives in sael.verification.plan_coverage."""
import sys
from sael.verification import plan_coverage as _implementation

sys.modules[__name__] = _implementation
