"""Compatibility module. Implementation lives in sael.ai.ai_context_collection."""
import sys
from sael.ai import ai_context_collection as _implementation

sys.modules[__name__] = _implementation
