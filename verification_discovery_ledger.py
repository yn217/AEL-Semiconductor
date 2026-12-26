"""Compatibility module. Implementation lives in sael.verification.verification_discovery_ledger."""
import sys
from sael.verification import verification_discovery_ledger as _implementation

sys.modules[__name__] = _implementation
