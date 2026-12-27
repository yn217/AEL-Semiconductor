"""Compatibility module. Implementation lives in sael.verification.formal_report."""
import sys
from sael.verification import formal_report as _implementation

sys.modules[__name__] = _implementation
