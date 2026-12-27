"""Compatibility module. Implementation lives in sael.analysis.gap_refutation."""
import sys
from sael.analysis import gap_refutation as _implementation

sys.modules[__name__] = _implementation
