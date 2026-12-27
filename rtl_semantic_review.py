"""Compatibility module. Implementation lives in sael.analysis.rtl_semantic_review."""
import sys
from sael.analysis import rtl_semantic_review as _implementation

sys.modules[__name__] = _implementation
