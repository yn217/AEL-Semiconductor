"""Compatibility module. Implementation lives in sael.analysis.extraction_eval."""
import sys
from sael.analysis import extraction_eval as _implementation

sys.modules[__name__] = _implementation
