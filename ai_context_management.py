"""Compatibility module. Implementation lives in sael.ai.ai_context_management."""
import sys
from sael.ai import ai_context_management as _implementation

sys.modules[__name__] = _implementation
