"""Compatibility module. Implementation lives in sael.verification.formal_check_coverage."""
import sys
from sael.verification import formal_check_coverage as _implementation

sys.modules[__name__] = _implementation
