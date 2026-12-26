"""Compatibility module. Implementation lives in sael.ai.ai_answer_review."""
import sys
from sael.ai import ai_answer_review as _implementation

sys.modules[__name__] = _implementation
