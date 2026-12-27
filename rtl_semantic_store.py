"""Compatibility module. Implementation lives in sael.analysis.rtl_semantic_store."""
import sys
from sael.analysis import rtl_semantic_store as _implementation

sys.modules[__name__] = _implementation
