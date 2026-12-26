"""Compatibility module. Implementation lives in sael.source.source_coverage_ledger."""
import sys
from sael.source import source_coverage_ledger as _implementation

sys.modules[__name__] = _implementation
