"""Compatibility module. Implementation lives in sael.verification.reference_workbench."""
import sys
from sael.verification import reference_workbench as _implementation

sys.modules[__name__] = _implementation
