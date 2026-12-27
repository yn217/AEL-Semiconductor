"""Compatibility module. Implementation lives in sael.verification.evidence_audit_record."""
import sys
from sael.verification import evidence_audit_record as _implementation

sys.modules[__name__] = _implementation
