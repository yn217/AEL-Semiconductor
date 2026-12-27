"""Compatibility module. Implementation lives in sael.analysis.rtl_intent_workbench."""
import sys
from sael.analysis import rtl_intent_workbench as _implementation

sys.modules[__name__] = _implementation
