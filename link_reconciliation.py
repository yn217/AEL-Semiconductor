"""Compatibility module. Implementation lives in sael.traceability.link_reconciliation."""
import sys
from sael.traceability import link_reconciliation as _implementation

sys.modules[__name__] = _implementation
