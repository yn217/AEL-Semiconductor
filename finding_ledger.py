"""Compatibility module. Implementation lives in sael.analysis.finding_ledger."""
import sys
from sael.analysis import finding_ledger as _implementation

sys.modules[__name__] = _implementation
