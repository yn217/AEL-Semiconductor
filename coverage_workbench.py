"""Compatibility module. Implementation lives in sael.verification.coverage_workbench. """
import sys
from sael.verification import coverage_workbench as _implementation

sys.modules[__name__] = _implementation
