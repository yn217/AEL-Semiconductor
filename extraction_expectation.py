"""Compatibility module. Implementation lives in sael.analysis.extraction_expectation."""
import sys
from sael.analysis import extraction_expectation as _implementation

sys.modules[__name__] = _implementation
