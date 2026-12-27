"""Compatibility module. Implementation lives in sael.analysis.extraction_perspectives."""
import sys
from sael.analysis import extraction_perspectives as _implementation

sys.modules[__name__] = _implementation
