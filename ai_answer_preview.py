"""Compatibility module. Implementation lives in sael.ai.ai_answer_preview."""
import sys
from sael.ai import ai_answer_preview as _implementation

sys.modules[__name__] = _implementation
