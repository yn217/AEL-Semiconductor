"""Compatibility module. Implementation lives in sael.verification.evidence_workbench."""
import sys
from sael.verification import evidence_workbench as _implementation

sys.modules[__name__] = _implementation
