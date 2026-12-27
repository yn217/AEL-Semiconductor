"""Compatibility module. Implementation lives in sael.traceability.combination_identity."""
import sys
from sael.traceability import combination_identity as _implementation

sys.modules[__name__] = _implementation
