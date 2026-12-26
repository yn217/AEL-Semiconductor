"""Compatibility module. Implementation lives in sael.verification.coverage_drilldown."""
import sys
from sael.verification import coverage_drilldown as _implementation

sys.modules[__name__] = _implementation
