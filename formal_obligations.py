"""Compatibility module. Implementation lives in sael.verification.formal_obligations. """
import sys
from sael.verification import formal_obligations as _implementation

sys.modules[__name__] = _implementation
