"""Compatibility module. Implementation lives in sael.analysis.rtl_intent_extraction."""
import sys
from sael.analysis import rtl_intent_extraction as _implementation

sys.modules[__name__] = _implementation
