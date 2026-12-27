"""Compatibility module. Implementation lives in sael.verification.evidence_adapters."""
import sys
from sael.verification import evidence_adapters as _implementation

sys.modules[__name__] = _implementation
