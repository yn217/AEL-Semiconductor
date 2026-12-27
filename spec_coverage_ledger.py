"""Compatibility module. Implementation lives in sael.analysis.spec_coverage_ledger."""
import sys
from sael.analysis import spec_coverage_ledger as _implementation

sys.modules[__name__] = _implementation
