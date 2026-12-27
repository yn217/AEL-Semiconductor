"""Compatibility module. Implementation lives in sael.analysis.interpretation_compare."""
import sys
from sael.analysis import interpretation_compare as _implementation

sys.modules[__name__] = _implementation
