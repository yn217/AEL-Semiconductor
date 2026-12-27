"""Compatibility module. Implementation lives in sael.verification.run_workbench."""
import sys
from sael.verification import run_workbench as _implementation

sys.modules[__name__] = _implementation
