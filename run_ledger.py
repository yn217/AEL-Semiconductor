"""Compatibility module. Implementation lives in sael.verification.run_ledger."""
import sys
from sael.verification import run_ledger as _implementation

sys.modules[__name__] = _implementation
