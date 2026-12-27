"""Compatibility module. Implementation lives in sael.analysis.extraction_compare."""
import sys
from sael.analysis import extraction_compare as _implementation

sys.modules[__name__] = _implementation
