"""Compatibility module. Implementation lives in sael.verification.code_coverage."""
import sys
from sael.verification import code_coverage as _implementation

sys.modules[__name__] = _implementation
