"""Compatibility module. Implementation lives in sael.verification.verification_result_gui."""
import sys
from sael.verification import verification_result_gui as _implementation

sys.modules[__name__] = _implementation
