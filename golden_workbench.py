"""Compatibility module. Implementation lives in sael.verification.golden_workbench."""
import sys
from sael.verification import golden_workbench as _implementation

sys.modules[__name__] = _implementation
